"""Forma normalizada del consumo de una llamada a Bedrock (decisión de
diseño #4, Constitución III). Cada adaptador de `services/bedrock/adapters/`
produce un `UsageRecord`; nada aguas abajo (metering, `phase_events`, el
panel de costos) vuelve a mirar la forma cruda de respuesta de un proveedor
concreto.
"""

from dataclasses import dataclass
from typing import Literal

UnitKind = Literal["tokens", "imagenes", "documentos"]


@dataclass(frozen=True)
class UsageRecord:
    units_in: int | None
    units_out: int | None
    unit_kind: UnitKind


def coerce_units(value: object) -> int | None:
    """Convierte un campo crudo de una respuesta de Bedrock a un entero no
    negativo, o `None` si el campo está ausente o es inválido (texto,
    negativo, tipo inesperado). Nunca lanza — una unidad ausente o
    malformada dentro de una respuesta por lo demás válida no debe tumbar la
    llamada; se refleja aguas abajo como `cost_status = no_calculable`
    (Constitución VII), nunca estimada."""
    if value is None:
        return None
    if isinstance(value, bool):
        return None
    if isinstance(value, int):
        return value if value >= 0 else None
    if isinstance(value, float) and value.is_integer():
        return int(value) if value >= 0 else None
    return None
