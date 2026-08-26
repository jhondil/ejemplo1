"""Conexión SQLite y esquema de las seis tablas de data-model.md.

SQL directo, sin ORM (CLAUDE.md, plan.md §Storage). Este módulo solo conoce
la forma de las tablas; no sabe nada de config ni de negocio — `config.py`
depende de él (para poblar `pricing_snapshots`), nunca al revés.
"""

import os
import sqlite3
from pathlib import Path

DEFAULT_DB_PATH = Path(__file__).resolve().parent.parent / "data" / "catalog.db"

SCHEMA = """
CREATE TABLE IF NOT EXISTS products (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    retailer TEXT NOT NULL,
    sku TEXT NOT NULL,
    source_url TEXT NOT NULL,
    image_path TEXT NOT NULL,
    image_hash TEXT NOT NULL,
    title TEXT NOT NULL,
    price REAL NOT NULL CHECK (price > 0),
    currency TEXT NOT NULL,
    in_stock INTEGER,
    raw_json TEXT NOT NULL,
    created_at TEXT NOT NULL DEFAULT (strftime('%Y-%m-%dT%H:%M:%fZ', 'now')),
    UNIQUE (retailer, sku)
);

CREATE TABLE IF NOT EXISTS attributes (
    product_id INTEGER PRIMARY KEY REFERENCES products (id),
    json TEXT NOT NULL,
    model_version TEXT NOT NULL,
    prompt_version TEXT NOT NULL,
    needs_review INTEGER NOT NULL DEFAULT 0,
    created_at TEXT NOT NULL DEFAULT (strftime('%Y-%m-%dT%H:%M:%fZ', 'now'))
);

CREATE TABLE IF NOT EXISTS embeddings (
    product_id INTEGER NOT NULL REFERENCES products (id),
    kind TEXT NOT NULL CHECK (kind IN ('image', 'text')),
    vector BLOB NOT NULL,
    dim INTEGER NOT NULL,
    model_version TEXT NOT NULL,
    PRIMARY KEY (product_id, kind)
);

CREATE TABLE IF NOT EXISTS query_log (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    mode TEXT NOT NULL CHECK (mode IN ('texto', 'similares', 'refinar')),
    query TEXT,
    source_product_id INTEGER REFERENCES products (id),
    decomposed_json TEXT,
    retrieved_ids TEXT,
    reranked_ids TEXT,
    latency_ms INTEGER,
    cost_micro_usd INTEGER,
    created_at TEXT NOT NULL DEFAULT (strftime('%Y-%m-%dT%H:%M:%fZ', 'now')),
    CHECK (
        (mode = 'texto' AND query IS NOT NULL AND source_product_id IS NULL)
        OR (mode = 'similares' AND query IS NULL AND source_product_id IS NOT NULL)
        OR (mode = 'refinar' AND query IS NOT NULL)
    )
);

CREATE TABLE IF NOT EXISTS phase_events (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    query_id INTEGER REFERENCES query_log (id),
    seq INTEGER NOT NULL,
    phase TEXT NOT NULL CHECK (
        phase IN (
            'extraccion', 'enriquecimiento', 'indexacion',
            'descomposicion', 'embedding', 'busqueda_vectorial',
            'rerank', 'otros'
        )
    ),
    executor TEXT NOT NULL,
    units_in INTEGER,
    units_out INTEGER,
    unit_kind TEXT CHECK (unit_kind IN ('tokens', 'imagenes', 'documentos')),
    cost_micro_usd INTEGER,
    cost_status TEXT NOT NULL CHECK (
        cost_status IN ('calculado', 'sin_costo', 'no_calculable')
    ),
    latency_ms INTEGER NOT NULL,
    started_at_offset_ms INTEGER NOT NULL,
    pricing_version TEXT NOT NULL,
    created_at TEXT NOT NULL DEFAULT (strftime('%Y-%m-%dT%H:%M:%fZ', 'now')),
    CHECK (
        (phase IN ('extraccion', 'enriquecimiento', 'indexacion') AND query_id IS NULL)
        OR
        (phase IN ('descomposicion', 'embedding', 'busqueda_vectorial', 'rerank', 'otros')
         AND query_id IS NOT NULL)
    ),
    CHECK (
        (cost_status = 'calculado' AND cost_micro_usd >= 0)
        OR (cost_status = 'sin_costo' AND cost_micro_usd = 0)
        OR (cost_status = 'no_calculable' AND cost_micro_usd IS NULL)
    )
);

CREATE INDEX IF NOT EXISTS idx_phase_events_query_id ON phase_events (query_id);

CREATE TABLE IF NOT EXISTS pricing_snapshots (
    pricing_version TEXT PRIMARY KEY,
    consulted_date TEXT NOT NULL,
    pricing_json TEXT NOT NULL,
    captured_at TEXT NOT NULL DEFAULT (strftime('%Y-%m-%dT%H:%M:%fZ', 'now'))
);
"""


def get_connection(db_path: str | Path | None = None) -> sqlite3.Connection:
    """Abre (creando si falta) el archivo SQLite y aplica el esquema.

    `db_path` explícito gana sobre `DATABASE_PATH` (útil en tests); sin
    ninguno de los dos, usa `back/data/catalog.db` (volumen persistente,
    Constitución IX).
    """
    path = Path(db_path) if db_path is not None else Path(os.environ.get("DATABASE_PATH", DEFAULT_DB_PATH))
    path.parent.mkdir(parents=True, exist_ok=True)
    conn = sqlite3.connect(path)
    conn.row_factory = sqlite3.Row
    conn.execute("PRAGMA foreign_keys = ON")
    init_db(conn)
    return conn


def init_db(conn: sqlite3.Connection) -> None:
    """Crea las seis tablas de data-model.md si todavía no existen."""
    conn.executescript(SCHEMA)
    conn.commit()
