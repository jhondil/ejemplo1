"""T023 — la fase `otros` hace que la suma de fases medidas + `otros`
iguale el reloj de pared total, con margen < 5 ms (decisión de diseño #5,
SC-005, Constitución IV)."""

import time

import pytest

from app.config import load_config
from app.db import get_connection
from app.services.bedrock.usage import UsageRecord
from app.services.metering.instrument import close_request_timing, instrument


@pytest.fixture
def conn(tmp_path):
    connection = get_connection(tmp_path / "test.db")
    yield connection
    connection.close()


@pytest.fixture
def cfg(conn):
    config = load_config(conn)
    conn.commit()
    return config


def _insert_query_log(conn, *, mode="texto", query="algo fresco tipo caipiriña"):
    cursor = conn.execute("INSERT INTO query_log (mode, query) VALUES (?, ?)", (mode, query))
    conn.commit()
    return cursor.lastrowid


def test_fase_otros_cuadra_el_reloj_de_pared_con_margen_menor_a_5ms(conn, cfg):
    query_id = _insert_query_log(conn)
    request_started_at = time.monotonic()

    with instrument(
        conn,
        query_id=query_id,
        phase="descomposicion",
        executor="claude-haiku",
        seq=1,
        pricing=cfg.pricing,
        pricing_version=cfg.pricing_version,
        pricing_slot="descomposicion",
        request_started_at=request_started_at,
    ) as event:
        time.sleep(0.01)
        event.set_usage(UsageRecord(units_in=50, units_out=10, unit_kind="tokens"))

    with instrument(
        conn,
        query_id=query_id,
        phase="busqueda_vectorial",
        executor="sistema",
        seq=2,
        pricing=cfg.pricing,
        pricing_version=cfg.pricing_version,
        pricing_slot=None,  # búsqueda local: cuesta 0 por naturaleza (sin_costo)
        request_started_at=request_started_at,
    ):
        time.sleep(0.01)

    # Tiempo de "red/serialización" que ningún `instrument()` cubrió — debe
    # terminar absorbido por `otros`, no perderse del cuadre total.
    time.sleep(0.01)

    total_wall_ms_snapshot = round((time.monotonic() - request_started_at) * 1000)
    otros_ms = close_request_timing(
        conn,
        query_id=query_id,
        seq=3,
        pricing_version=cfg.pricing_version,
        request_started_at=request_started_at,
    )
    conn.commit()

    rows = conn.execute(
        "SELECT phase, executor, latency_ms, cost_status, cost_micro_usd, units_in, units_out, unit_kind "
        "FROM phase_events WHERE query_id = ? ORDER BY seq",
        (query_id,),
    ).fetchall()

    assert [row["phase"] for row in rows] == ["descomposicion", "busqueda_vectorial", "otros"]
    suma_fases_ms = sum(row["latency_ms"] for row in rows)

    # Regla de cuadre (data-model.md §Regla de cuadre, SC-005): la suma de
    # `phase_events.latency_ms` de la petición, incluido `otros`, iguala el
    # reloj de pared total con margen < 5 ms.
    assert abs(suma_fases_ms - total_wall_ms_snapshot) < 5

    descomposicion, busqueda_vectorial, otros = rows
    assert descomposicion["cost_status"] == "calculado"
    assert descomposicion["cost_micro_usd"] == 80  # 50 tok_in*0.0000008 + 10 tok_out*0.000004, en micro-USD
    assert descomposicion["unit_kind"] == "tokens"

    assert busqueda_vectorial["cost_status"] == "sin_costo"
    assert busqueda_vectorial["cost_micro_usd"] == 0
    assert busqueda_vectorial["units_in"] is None

    assert otros["executor"] == "sistema"
    assert otros["cost_status"] == "sin_costo"
    assert otros["cost_micro_usd"] == 0
    assert otros["units_in"] is None
    assert otros["units_out"] is None
    assert otros["unit_kind"] is None
    assert otros["latency_ms"] == otros_ms
    assert otros_ms >= 0


def test_fase_otros_nunca_negativa_si_las_fases_medidas_superan_el_snapshot(conn, cfg):
    """Si por cualquier motivo `Σ(fases medidas)` superara ligeramente el
    reloj de pared vuelto a medir al cerrar, `otros` se pisa en 0 en vez de
    escribir una latencia negativa (`max(..., 0)` — instrument.py)."""
    query_id = _insert_query_log(conn)
    request_started_at = time.monotonic()

    with instrument(
        conn,
        query_id=query_id,
        phase="descomposicion",
        executor="claude-haiku",
        seq=1,
        pricing=cfg.pricing,
        pricing_version=cfg.pricing_version,
        pricing_slot="descomposicion",
        request_started_at=request_started_at,
    ) as event:
        event.set_usage(UsageRecord(units_in=None, units_out=None, unit_kind="tokens"))

    otros_ms = close_request_timing(
        conn,
        query_id=query_id,
        seq=2,
        pricing_version=cfg.pricing_version,
        request_started_at=request_started_at,
    )
    conn.commit()

    assert otros_ms >= 0
