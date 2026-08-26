"""`metering.instrument()` — el único punto por el que pasa toda llamada a
un modelo o a la búsqueda vectorial antes de que su costo/tiempo quede en
`phase_events` (Constitución IV). Reloj monótono (decisión de diseño #6),
escritura en bloque `try/finally` (FR-044: una fase que falla igual queda
registrada), y resolución de `cost_status` contra el `pricing_version`
vigente (FR-036, FR-043).

`register_pricing_snapshot()` en `config.py` ya estableció el precedente: el
control de transacción es de quien abre la conexión. Ninguna función de este
módulo hace `commit()`.
"""

import sqlite3
import time
from collections.abc import Iterator
from contextlib import contextmanager
from dataclasses import dataclass

from app.config import PricingConfig, UnitRate
from app.services.bedrock.usage import UsageRecord

# Fases sin llamada a modelo (búsqueda vectorial local, la fase residual
# `otros`) no tienen `executor` de negocio propio — se registran bajo este
# nombre fijo, nunca inventado por el llamador.
SYSTEM_EXECUTOR = "sistema"

CostStatus = str  # 'calculado' | 'sin_costo' | 'no_calculable'


@dataclass
class MeteringEvent:
    """Objeto mutable que `instrument()` entrega al bloque `with`. El código
    dentro del bloque le asigna el `UsageRecord` que produjo la llamada a
    Bedrock (si la fase tiene una) antes de salir del bloque; si nunca se
    asigna, la fase se resuelve `no_calculable` cuando tenía un
    `pricing_slot` esperando uso, o `sin_costo` cuando no lo tenía."""

    usage: UsageRecord | None = None

    def set_usage(self, usage: UsageRecord | None) -> None:
        self.usage = usage


def _elapsed_ms(started_at: float) -> int:
    return round((time.monotonic() - started_at) * 1000)


def _cost_micro_usd(rate: UnitRate, usage: UsageRecord) -> int | None:
    """`None` si no hay ninguna combinación unidad/tarifa calculable (p. ej.
    `units_in` ausente y la tarifa no declara `usd_per_unit_out`) — nunca se
    estima con lo que sí hay disponible (Constitución VII)."""
    total_usd = 0.0
    counted = False
    if usage.units_in is not None and rate.usd_per_unit_in is not None:
        total_usd += usage.units_in * rate.usd_per_unit_in
        counted = True
    if usage.units_out is not None and rate.usd_per_unit_out is not None:
        total_usd += usage.units_out * rate.usd_per_unit_out
        counted = True
    if not counted:
        return None
    return round(total_usd * 1_000_000)


def _resolve_cost(
    *, pricing: PricingConfig, pricing_slot: str | None, usage: UsageRecord | None
) -> tuple[CostStatus, int | None, str | None, int | None, int | None]:
    """Devuelve `(cost_status, cost_micro_usd, unit_kind, units_in, units_out)`.

    - `pricing_slot is None`: la fase no cuesta por naturaleza (búsqueda
      vectorial local, `otros`) — `sin_costo`, `0`, sin unidades.
    - `usage is None` con `pricing_slot` presente: la fase sí llama a un
      modelo pero nadie asignó uso (p. ej. la llamada falló antes de
      reportarlo) — `no_calculable`, `null`.
    - `usage` presente sin tarifa vigente para su `unit_kind`, o sin ninguna
      unidad calculable contra la tarifa — `no_calculable`, `null`, pero
      con las unidades crudas preservadas (Constitución III: se guardan
      aunque el costo no se pueda calcular).
    - En cualquier otro caso, `calculado` con el costo real.
    """
    if pricing_slot is None:
        return "sin_costo", 0, None, None, None
    if usage is None:
        return "no_calculable", None, None, None, None
    rate = pricing.rate_for(pricing_slot, usage.unit_kind)
    cost_micro_usd = _cost_micro_usd(rate, usage) if rate is not None else None
    cost_status = "calculado" if cost_micro_usd is not None else "no_calculable"
    return cost_status, cost_micro_usd, usage.unit_kind, usage.units_in, usage.units_out


@contextmanager
def instrument(
    conn: sqlite3.Connection,
    *,
    query_id: int | None,
    phase: str,
    executor: str,
    seq: int,
    pricing: PricingConfig,
    pricing_version: str,
    pricing_slot: str | None,
    request_started_at: float,
) -> Iterator[MeteringEvent]:
    """Cronometra y registra una fase de `phase_events`.

    `query_id`: `None` para las tres fases de catálogo (`extraccion`,
    `enriquecimiento`, `indexacion`); obligatorio para las de consulta —
    el `CHECK` de `db.py` rechaza la combinación equivocada (Constitución V).

    `pricing_slot`: la clave de `config/models.yaml`/`pricing.yaml` para
    tarifar esta fase (p. ej. `'descomposicion'`), o `None` si la fase no
    llama a ningún modelo (`busqueda_vectorial`, `otros`).

    `request_started_at`: `time.monotonic()` capturado una sola vez al abrir
    la petición completa — de ahí se deriva `started_at_offset_ms`.

    Uso:
        with instrument(conn, query_id=42, phase="descomposicion",
                         executor=model_id, seq=1, pricing=cfg.pricing,
                         pricing_version=cfg.pricing_version,
                         pricing_slot="descomposicion",
                         request_started_at=t0) as event:
            body = bedrock_client.invoke_model(model_id=model_id, body=...)
            event.set_usage(normalize_claude_usage(body))
    """
    event = MeteringEvent()
    phase_started_at = time.monotonic()
    try:
        yield event
    finally:
        latency_ms = _elapsed_ms(phase_started_at)
        offset_ms = round((phase_started_at - request_started_at) * 1000)
        cost_status, cost_micro_usd, unit_kind, units_in, units_out = _resolve_cost(
            pricing=pricing, pricing_slot=pricing_slot, usage=event.usage
        )
        conn.execute(
            "INSERT INTO phase_events "
            "(query_id, seq, phase, executor, units_in, units_out, unit_kind, "
            " cost_micro_usd, cost_status, latency_ms, started_at_offset_ms, pricing_version) "
            "VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)",
            (
                query_id,
                seq,
                phase,
                executor,
                units_in,
                units_out,
                unit_kind,
                cost_micro_usd,
                cost_status,
                latency_ms,
                offset_ms,
                pricing_version,
            ),
        )


def close_request_timing(
    conn: sqlite3.Connection,
    *,
    query_id: int,
    seq: int,
    pricing_version: str,
    request_started_at: float,
) -> int:
    """Cierra una petición con la fase residual `otros` (decisión de diseño
    #5, SC-005): `reloj_de_pared_total − Σ(fases medidas)`. Se calcula por
    diferencia, nunca se mide directamente, para que los tramos *siempre*
    sumen el total sin depender de instrumentar cada micro-paso de red o
    serialización. `otros` nunca cuesta (`sin_costo`, `0`) y no consume
    unidades de modelo. Devuelve la latencia asignada a `otros`, en ms.
    """
    total_wall_ms = _elapsed_ms(request_started_at)
    measured_ms = conn.execute(
        "SELECT COALESCE(SUM(latency_ms), 0) AS total FROM phase_events WHERE query_id = ?",
        (query_id,),
    ).fetchone()["total"]
    otros_ms = max(total_wall_ms - measured_ms, 0)
    conn.execute(
        "INSERT INTO phase_events "
        "(query_id, seq, phase, executor, units_in, units_out, unit_kind, "
        " cost_micro_usd, cost_status, latency_ms, started_at_offset_ms, pricing_version) "
        "VALUES (?, ?, 'otros', ?, NULL, NULL, NULL, 0, 'sin_costo', ?, ?, ?)",
        (query_id, seq, SYSTEM_EXECUTOR, otros_ms, measured_ms, pricing_version),
    )
    return otros_ms
