"""Correcciones al Bloque 3 pedidas tras revisión de `metering.instrument()`:

1. Olvidar `event.set_usage()` en un bloque que termina SIN excepción es un
   bug de código y debe fallar ruidosamente — nunca degradar en silencio a
   `cost_status = no_calculable`, que es el resultado legítimo cuando el
   bloque SÍ terminó con excepción.
2. Un fallo del propio `INSERT` a `phase_events` dentro del `finally` nunca
   debe reemplazar/enmascarar una excepción que ya venía propagándose desde
   el bloque `with`.
"""

import sqlite3
import time

import pytest

from app.config import load_config
from app.db import get_connection
from app.exceptions import ModelTimeoutError, ModelUnavailableError
from app.services.bedrock.usage import UsageRecord
from app.services.metering.instrument import instrument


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


# ---------------------------------------------------------------------------
# Corrección 1 — olvidar set_usage() sin excepción es un bug, no no_calculable
# ---------------------------------------------------------------------------


def test_olvidar_set_usage_sin_excepcion_falla_ruidosamente(conn, cfg):
    query_id = _insert_query_log(conn)
    request_started_at = time.monotonic()

    with pytest.raises(RuntimeError, match="event.set_usage"):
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
        ):
            pass  # bug: nunca se llama event.set_usage()
    conn.commit()

    # FR-044: la fase queda igual registrada — el bug se avisa ruidosamente,
    # pero no se pierde el hecho de que la fase corrió.
    row = conn.execute(
        "SELECT cost_status, units_in FROM phase_events WHERE query_id = ? AND phase = 'descomposicion'",
        (query_id,),
    ).fetchone()
    assert row is not None
    assert row["cost_status"] == "no_calculable"
    assert row["units_in"] is None


def test_pricing_slot_none_nunca_dispara_el_bug_check(conn, cfg):
    """Una fase sin costo (`pricing_slot=None`, p. ej. búsqueda vectorial)
    nunca debía llamar `set_usage()` en primer lugar — no calificarla como
    "bug" es tan importante como detectar el bug real."""
    query_id = _insert_query_log(conn)
    request_started_at = time.monotonic()

    with instrument(
        conn,
        query_id=query_id,
        phase="busqueda_vectorial",
        executor="sistema",
        seq=1,
        pricing=cfg.pricing,
        pricing_version=cfg.pricing_version,
        pricing_slot=None,
        request_started_at=request_started_at,
    ):
        pass
    conn.commit()

    row = conn.execute(
        "SELECT cost_status FROM phase_events WHERE query_id = ? AND phase = 'busqueda_vectorial'",
        (query_id,),
    ).fetchone()
    assert row["cost_status"] == "sin_costo"


def test_usage_ausente_tras_excepcion_real_no_dispara_el_bug_check(conn, cfg):
    """Si el bloque SÍ terminó con excepción, `usage is None` sigue siendo
    el resultado legítimo: debe propagarse la excepción real del proveedor,
    nunca el `RuntimeError` del bug check."""
    query_id = _insert_query_log(conn)
    request_started_at = time.monotonic()

    with pytest.raises(ModelTimeoutError):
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
        ):
            raise ModelTimeoutError("bedrock no respondió a tiempo")
    conn.commit()

    row = conn.execute(
        "SELECT cost_status FROM phase_events WHERE query_id = ? AND phase = 'descomposicion'",
        (query_id,),
    ).fetchone()
    assert row["cost_status"] == "no_calculable"


def test_llamar_set_usage_evita_el_bug_check_camino_feliz(conn, cfg):
    """No debe haber falso positivo: llamar `set_usage()` normalmente no
    dispara nada — regresión explícita contra el camino feliz."""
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
        event.set_usage(UsageRecord(units_in=50, units_out=10, unit_kind="tokens"))
    conn.commit()

    row = conn.execute(
        "SELECT cost_status FROM phase_events WHERE query_id = ? AND phase = 'descomposicion'",
        (query_id,),
    ).fetchone()
    assert row["cost_status"] == "calculado"


# ---------------------------------------------------------------------------
# Corrección 2 — un INSERT fallido nunca enmascara la excepción original
# ---------------------------------------------------------------------------

# query_id que jamás existe en query_log — el CHECK de phase_events se
# cumple igual (phase de consulta + query_id no nulo), pero el FK del
# INSERT falla siempre. Aísla el fallo de escritura de cualquier otra
# condición.
_BOGUS_QUERY_ID = 999_999


def test_insert_fallido_no_enmascara_excepcion_original_del_bloque(conn, cfg):
    request_started_at = time.monotonic()

    with pytest.raises(ModelUnavailableError) as exc_info:
        with instrument(
            conn,
            query_id=_BOGUS_QUERY_ID,
            phase="descomposicion",
            executor="claude-haiku",
            seq=1,
            pricing=cfg.pricing,
            pricing_version=cfg.pricing_version,
            pricing_slot="descomposicion",
            request_started_at=request_started_at,
        ) as event:
            event.set_usage(UsageRecord(units_in=10, units_out=5, unit_kind="tokens"))
            raise ModelUnavailableError("bedrock cayó a mitad de la llamada")

    # Lo que llega al llamador es la excepción real del proveedor —
    # nunca el sqlite3.IntegrityError del INSERT fallido.
    assert "bedrock cayó a mitad de la llamada" in str(exc_info.value)
    assert not isinstance(exc_info.value, sqlite3.Error)

    # El INSERT sí falló de verdad (FK inexistente) — no quedó fila.
    row = conn.execute(
        "SELECT COUNT(*) AS n FROM phase_events WHERE query_id = ?", (_BOGUS_QUERY_ID,)
    ).fetchone()
    assert row["n"] == 0


def test_insert_fallido_se_propaga_si_no_habia_ninguna_excepcion_en_curso(conn, cfg):
    """El otro lado de la corrección 2: sin ninguna excepción real en
    camino, el fallo del propio INSERT es el único error de la operación y
    NO debe silenciarse."""
    request_started_at = time.monotonic()

    with pytest.raises(sqlite3.IntegrityError):
        with instrument(
            conn,
            query_id=_BOGUS_QUERY_ID,
            phase="descomposicion",
            executor="claude-haiku",
            seq=1,
            pricing=cfg.pricing,
            pricing_version=cfg.pricing_version,
            pricing_slot="descomposicion",
            request_started_at=request_started_at,
        ) as event:
            event.set_usage(UsageRecord(units_in=10, units_out=5, unit_kind="tokens"))
