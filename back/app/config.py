"""Carga y validación de la configuración del proyecto.

Fuente única de verdad (Constitución X): `sources.yaml`, `pricing.yaml`,
`attributes.yaml` y `models.yaml` en `back/config/`. Todo consumidor pasa
por `load_config()` y recibe modelos Pydantic ya validados — ningún módulo
aguas abajo debe volver a leer o parsear estos YAML por su cuenta.

También resuelve `pricing_version` (data-model.md §Historial de tarifas):
un hash SHA-256 del contenido canónico de `pricing.yaml`, nunca un valor
que el operador declare a mano, para que editar precios sin "subir la
versión" sea estructuralmente imposible.
"""

import hashlib
import json
import os
import sqlite3
from datetime import date
from pathlib import Path
from typing import Literal

import yaml
from pydantic import BaseModel, Field, model_validator

from app.exceptions import PricingIntegrityError, PricingSlotMismatchError

CONFIG_DIR = Path(__file__).resolve().parent.parent / "config"


# ---------------------------------------------------------------------------
# sources.yaml
# ---------------------------------------------------------------------------


class Store(BaseModel):
    retailer: str
    base_url: str
    category_url: str


class SourcesConfig(BaseModel):
    stores: list[Store]

    @model_validator(mode="after")
    def _rango_de_tiendas(self) -> "SourcesConfig":
        if not (3 <= len(self.stores) <= 5):
            raise ValueError(
                f"sources.yaml debe declarar entre 3 y 5 tiendas (FR-001); "
                f"tiene {len(self.stores)}"
            )
        return self


# ---------------------------------------------------------------------------
# pricing.yaml
# ---------------------------------------------------------------------------

UnitKind = Literal["tokens", "imagenes", "documentos"]


class UnitRate(BaseModel):
    usd_per_unit_in: float | None = None
    usd_per_unit_out: float | None = None


class PricingConfig(BaseModel):
    consulted_date: date
    rates: dict[str, dict[UnitKind, UnitRate]]

    def rate_for(self, slot: str, unit_kind: str) -> UnitRate | None:
        """Tarifa vigente para `slot`/`unit_kind`, o `None` si no hay
        precio declarado. Quien llama debe tratar `None` como
        `cost_status = no_calculable` (Constitución VII, FR-043) — nunca
        como costo cero."""
        return self.rates.get(slot, {}).get(unit_kind)

    def canonical_json(self) -> str:
        """Serialización determinista del contenido completo (tabla de
        precios + `consulted_date`) usada para derivar `pricing_version`
        (T013) — mismas claves, mismo orden, siempre, sin importar el
        orden en que quedaron escritas en el YAML."""
        payload = self.model_dump(mode="json")
        return json.dumps(payload, sort_keys=True, ensure_ascii=False)


# ---------------------------------------------------------------------------
# attributes.yaml — enums cerrados (Constitución VI)
# ---------------------------------------------------------------------------

# `motivo` y `descripcion` son texto libre acotado (data-model.md): nunca
# tienen entrada en attributes.yaml porque no hay enum contra el que
# validarlos — declarar un enum vacío para ellos sería un enum falso.
FREE_TEXT_ATTRIBUTE_FIELDS = ("motivo", "descripcion")


class AttributesConfig(BaseModel):
    color_primario: list[str]
    color_secundario: list[str]
    patron: list[str]
    tejido: list[str]
    cuello: list[str]
    manga: list[str]
    corte: list[str]
    formalidad: list[str]
    temporada: list[str]

    def enum_for(self, field: str) -> list[str] | None:
        """Valores permitidos para `field`. `None` significa "`field` es
        texto libre, no tiene enum" (nunca "no existe": un `field`
        desconocido lanza `KeyError` en vez de devolver `None` en
        silencio, para no confundir ambos casos)."""
        if field in FREE_TEXT_ATTRIBUTE_FIELDS:
            return None
        if field not in self.__class__.model_fields:
            raise KeyError(f"'{field}' no es un atributo declarado en attributes.yaml")
        return getattr(self, field)

    def is_valid(self, field: str, value: str | None) -> bool:
        """`True` si `value` cae dentro del enum de `field`, si `field` es
        texto libre, o si `value` es `None` (todo campo de este esquema
        acepta `null` tras agotar el reintento de enum — Constitución VI)."""
        if value is None:
            return True
        enum = self.enum_for(field)
        return enum is None or value in enum


# ---------------------------------------------------------------------------
# models.yaml
# ---------------------------------------------------------------------------

REQUIRED_MODEL_SLOTS = frozenset(
    {"extraccion_html", "enriquecimiento_visual", "descomposicion", "embedding", "rerank"}
)
REQUIRED_FUSION_MODES = frozenset({"texto", "similares", "refinar"})


class ModelSlot(BaseModel):
    model_id: str


class FusionWeights(BaseModel):
    texto: float
    imagen: float

    @model_validator(mode="after")
    def _pesos_suman_uno(self) -> "FusionWeights":
        total = round(self.texto + self.imagen, 6)
        if total != 1.0:
            raise ValueError(f"los pesos de fusión deben sumar 1.0; suman {total}")
        return self


class Thresholds(BaseModel):
    decomposition_confidence: float = Field(ge=0.0, le=1.0)
    min_similarity: float = Field(ge=0.0, le=1.0)
    phash_distance: int = Field(ge=0)
    model_failure_streak: int = Field(ge=1)


class ModelsConfig(BaseModel):
    embedding_dim: int
    slots: dict[str, ModelSlot]
    fusion_weights: dict[str, FusionWeights]
    thresholds: Thresholds

    @model_validator(mode="after")
    def _slots_y_modos_completos(self) -> "ModelsConfig":
        faltantes_slot = REQUIRED_MODEL_SLOTS - self.slots.keys()
        if faltantes_slot:
            raise ValueError(f"models.yaml no declara model_id para: {sorted(faltantes_slot)}")
        faltantes_modo = REQUIRED_FUSION_MODES - self.fusion_weights.keys()
        if faltantes_modo:
            raise ValueError(f"models.yaml no declara fusion_weights para: {sorted(faltantes_modo)}")
        return self

    def model_id_for(self, slot: str) -> str:
        return self.slots[slot].model_id


# ---------------------------------------------------------------------------
# Variables de entorno
# ---------------------------------------------------------------------------


class EnvConfig(BaseModel):
    aws_region: str = "us-east-1"


def _load_env() -> EnvConfig:
    return EnvConfig(aws_region=os.environ.get("AWS_REGION", "us-east-1"))


# ---------------------------------------------------------------------------
# Configuración agregada + pricing_version
# ---------------------------------------------------------------------------


class AppConfig(BaseModel):
    sources: SourcesConfig
    pricing: PricingConfig
    attributes: AttributesConfig
    models: ModelsConfig
    pricing_version: str
    env: EnvConfig


def _read_yaml(path: Path) -> dict:
    with path.open("r", encoding="utf-8") as fh:
        return yaml.safe_load(fh)


def load_sources(config_dir: Path = CONFIG_DIR) -> SourcesConfig:
    return SourcesConfig.model_validate(_read_yaml(config_dir / "sources.yaml"))


def load_pricing(config_dir: Path = CONFIG_DIR) -> PricingConfig:
    return PricingConfig.model_validate(_read_yaml(config_dir / "pricing.yaml"))


def load_attributes(config_dir: Path = CONFIG_DIR) -> AttributesConfig:
    return AttributesConfig.model_validate(_read_yaml(config_dir / "attributes.yaml"))


def load_models(config_dir: Path = CONFIG_DIR) -> ModelsConfig:
    return ModelsConfig.model_validate(_read_yaml(config_dir / "models.yaml"))


def compute_pricing_version(pricing: PricingConfig) -> str:
    """Hash SHA-256 del contenido canónico de `pricing.yaml`. Dos
    contenidos distintos no pueden compartir versión, y el mismo contenido
    nunca genera dos versiones distintas (data-model.md §Historial de
    tarifas)."""
    canonical = pricing.canonical_json()
    return hashlib.sha256(canonical.encode("utf-8")).hexdigest()


def register_pricing_snapshot(
    conn: sqlite3.Connection, pricing: PricingConfig, pricing_version: str
) -> None:
    """Inserta el snapshot en `pricing_snapshots` si su hash todavía no
    existe. Si ya existe, verifica que el contenido recién leído coincida
    con el guardado; si difieren, falla de forma ruidosa (`PricingIntegrityError`)
    en vez de continuar como si el snapshot fuera correcto — salvaguarda
    contra un caso extremo (edición manual de la tabla, bug de
    serialización), no porque el hash lo requiera en el caso normal.

    Deliberadamente NO hace `commit()`: la conexión la abrió quien llama, y
    es quien decide cuándo confirmar la transacción — normalmente junto con
    el resto de su propio trabajo de la corrida (p. ej. `acquire`/`enrich`
    procesando en lote), para que este INSERT nunca confirme por su cuenta
    trabajo a medias de una transacción más grande que todavía no terminó."""
    canonical = pricing.canonical_json()
    row = conn.execute(
        "SELECT pricing_json FROM pricing_snapshots WHERE pricing_version = ?",
        (pricing_version,),
    ).fetchone()
    if row is None:
        conn.execute(
            "INSERT INTO pricing_snapshots (pricing_version, consulted_date, pricing_json) "
            "VALUES (?, ?, ?)",
            (pricing_version, pricing.consulted_date.isoformat(), canonical),
        )
        return
    if row["pricing_json"] != canonical:
        raise PricingIntegrityError(pricing_version)


def _validate_pricing_matches_slots(models: ModelsConfig, pricing: PricingConfig) -> None:
    """Todo slot declarado en `models.yaml` debe tener tarifa en
    `pricing.yaml`, y toda tarifa declarada en `pricing.yaml` debe
    corresponder a un slot declarado en `models.yaml` — correspondencia
    exacta entre ambos conjuntos de claves. Sin esto, un error de tipeo en
    un nombre de slot se disfraza de `no_calculable` (una decisión válida
    de Constitución VII) en vez de mostrarse como lo que es: un archivo de
    configuración mal escrito."""
    slots_declarados = set(models.slots.keys())
    slots_con_tarifa = set(pricing.rates.keys())
    slots_sin_tarifa = slots_declarados - slots_con_tarifa
    claves_sin_slot = slots_con_tarifa - slots_declarados
    if slots_sin_tarifa or claves_sin_slot:
        raise PricingSlotMismatchError(slots_sin_tarifa, claves_sin_slot)


def load_config(
    conn: sqlite3.Connection | None = None, config_dir: Path = CONFIG_DIR
) -> AppConfig:
    """Punto único de entrada: carga y valida los cuatro YAML, verifica que
    `pricing.yaml` y `models.yaml` declaren exactamente los mismos slots, y
    deriva `pricing_version`. Si se pasa una conexión abierta, registra o
    verifica ese hash en `pricing_snapshots` (T013) — pero **no hace
    `commit()`**: la transacción sigue bajo control de quien abrió y pasó
    esa conexión, igual que documenta `register_pricing_snapshot()`. Sin
    conexión, calcula igual el hash pero no deja rastro histórico; útil
    para validar solo el YAML (p. ej. en un smoke test) sin depender de la
    base de datos."""
    sources = load_sources(config_dir)
    pricing = load_pricing(config_dir)
    attributes = load_attributes(config_dir)
    models = load_models(config_dir)
    _validate_pricing_matches_slots(models, pricing)
    pricing_version = compute_pricing_version(pricing)
    if conn is not None:
        register_pricing_snapshot(conn, pricing, pricing_version)
    return AppConfig(
        sources=sources,
        pricing=pricing,
        attributes=attributes,
        models=models,
        pricing_version=pricing_version,
        env=_load_env(),
    )
