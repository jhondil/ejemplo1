"""Construcción de `Cost`/`Timing` a partir de `phase_events` (T020) e
infraestructura compartida de respuesta — streaming NDJSON y mapeo de
excepción a `Error` (T021). `phase_events` es la única fuente de verdad
(Constitución IV): ningún router calcula estos totales de otra forma, y
ninguna excepción se traduce a HTTP fuera de esta función.
"""

import json
import sqlite3
from collections.abc import AsyncIterator

from fastapi.responses import StreamingResponse

from app.config import PricingConfig
from app.exceptions import ModelThrottledError, ModelTimeoutError, ModelUnavailableError

# Presupuesto de latencia de una consulta completa (spec SC-006: p95 < 2000
# ms). No es un valor tuneable por config — es una meta de producto fija del
# spec, distinta de los umbrales operativos de `config/models.yaml`
# (research.md "Dónde y cómo viven los umbrales configurables").
QUERY_LATENCY_BUDGET_MS = 2000


# ---------------------------------------------------------------------------
# T020 — Cost / Timing a partir de phase_events
# ---------------------------------------------------------------------------


def build_cost(conn: sqlite3.Connection, *, query_id: int | None, pricing: PricingConfig) -> dict | None:
    """`Cost` de una consulta, agregando sus `phase_events`. `query_id=None`
    devuelve un `Cost` vacío pero `calculable=True` (cero fases registradas,
    no "no calculable") — distinto de que el llamador decida no incluir
    `cost` en absoluto (eso es responsabilidad de quien construye el `Error`,
    ver `exception_to_error`)."""
    rows = (
        []
        if query_id is None
        else conn.execute(
            "SELECT phase, executor, units_in, units_out, unit_kind, cost_micro_usd, cost_status "
            "FROM phase_events WHERE query_id = ? ORDER BY seq",
            (query_id,),
        ).fetchall()
    )
    return _cost_from_rows(rows, pricing)


def _cost_from_rows(rows, pricing: PricingConfig) -> dict:
    calculable = not any(row["cost_status"] == "no_calculable" for row in rows)
    total_micro_usd = sum(row["cost_micro_usd"] for row in rows if row["cost_micro_usd"] is not None)

    breakdown = []
    for row in rows:
        micro = row["cost_micro_usd"]
        usd = None if micro is None else micro / 1_000_000
        pct_of_total = None if micro is None or total_micro_usd == 0 else (micro / total_micro_usd) * 100
        breakdown.append(
            {
                "phase": row["phase"],
                "model_id": row["executor"],
                "units_in": row["units_in"],
                "units_out": row["units_out"],
                "unit_kind": row["unit_kind"],
                "usd": usd,
                "pct_of_total": pct_of_total,
            }
        )

    total_usd = total_micro_usd / 1_000_000
    return {
        "total_usd": total_usd,
        "per_1000_usd": total_usd * 1000,
        "calculable": calculable,
        "pricing_date": pricing.consulted_date.isoformat(),
        "breakdown": breakdown,
    }


def build_timing(conn: sqlite3.Connection, *, query_id: int | None) -> dict:
    """`Timing` de una consulta, agregando sus `phase_events`. `pct_of_budget`
    en puntos porcentuales (0-100), mismo criterio que `Cost.pct_of_total`."""
    rows = (
        []
        if query_id is None
        else conn.execute(
            "SELECT phase, executor, seq, started_at_offset_ms, latency_ms "
            "FROM phase_events WHERE query_id = ? ORDER BY seq",
            (query_id,),
        ).fetchall()
    )
    total_ms = sum(row["latency_ms"] for row in rows)
    phases = [
        {
            "phase": row["phase"],
            "executor": row["executor"],
            "seq": row["seq"],
            "offset_ms": row["started_at_offset_ms"],
            "duration_ms": row["latency_ms"],
        }
        for row in rows
    ]
    pct_of_budget = (total_ms / QUERY_LATENCY_BUDGET_MS) * 100
    return {
        "total_ms": total_ms,
        "budget_ms": QUERY_LATENCY_BUDGET_MS,
        "pct_of_budget": pct_of_budget,
        "phases": phases,
    }


# ---------------------------------------------------------------------------
# T021(a) — helper de StreamingResponse NDJSON
# ---------------------------------------------------------------------------


def ndjson_response(parts: AsyncIterator[dict]) -> StreamingResponse:
    """Envuelve un generador asíncrono de partes (`dict` ya listos para
    serializar, cada uno con su propio discriminador `part`) en un
    `StreamingResponse` NDJSON — `Content-Type: application/x-ndjson`, una
    línea JSON por parte, cada línea enviada (`flush`) en cuanto está lista.
    Usado por `POST /api/search` y `POST /api/refine` (contracts/api.md
    §Transporte, FR-056)."""

    async def _generate() -> AsyncIterator[bytes]:
        async for part in parts:
            yield json.dumps(part, ensure_ascii=False).encode("utf-8") + b"\n"

    return StreamingResponse(_generate(), media_type="application/x-ndjson")


# ---------------------------------------------------------------------------
# T021(b) — mapeo excepción -> Error único (contracts/api.md §Contrato de
# error único)
# ---------------------------------------------------------------------------

# (status_code, error, message). `product_not_found`/`malformed_request` no
# viven aquí: sus manejadores (T006) nunca reconstruyen `cost` — es siempre
# `null` por contrato, sin necesidad de esta función.
_ERROR_BY_EXCEPTION_TYPE: dict[type[Exception], tuple[int, str, str]] = {
    ModelUnavailableError: (
        502,
        "model_unavailable",
        "El proveedor de modelo no está disponible en este momento.",
    ),
    ModelTimeoutError: (
        504,
        "model_timeout",
        "El proveedor de modelo tardó demasiado en responder.",
    ),
    ModelThrottledError: (
        429,
        "model_throttled",
        "El proveedor de modelo está limitando la tasa de peticiones. Intenta de nuevo en unos segundos.",
    ),
}


def _internal_error_message(request_id: str) -> str:
    return f"Ocurrió un error inesperado. Si persiste, repórtalo con este identificador: {request_id}"


def exception_to_error(
    exc: Exception,
    *,
    conn: sqlite3.Connection,
    query_id: int | None,
    request_id: str,
    pricing: PricingConfig,
) -> tuple[int, dict]:
    """Traduce cualquier excepción — prevista (`ModelUnavailableError`,
    `ModelTimeoutError`, `ModelThrottledError`) o no (todo lo demás,
    `internal_error`) — al `Error` único de contracts/api.md, con `cost`
    reconstruido desde los `phase_events` ya registrados de esta petición
    (T020) en vez de `null`, siempre que exista un `query_id` — nunca un
    segundo cálculo divergente del que ya vive en `phase_events`
    (Constitución IV).

    Reutilizada tanto por el helper de streaming (línea 2, `part: 'error'`)
    como por los manejadores globales de excepción de `main.py` (T006) para
    las rutas sin streaming.

    Devuelve `(status_code, error_body)` — `error_body` ya tiene la forma
    exacta del modelo Pydantic `Error` (`error`, `message`, `cost`,
    `request_id`), lista para `JSONResponse`/como línea NDJSON.
    """
    status_code, error, message = _ERROR_BY_EXCEPTION_TYPE.get(
        type(exc), (500, "internal_error", _internal_error_message(request_id))
    )
    cost = build_cost(conn, query_id=query_id, pricing=pricing) if query_id is not None else None
    error_body = {"error": error, "message": message, "cost": cost, "request_id": request_id}
    return status_code, error_body
