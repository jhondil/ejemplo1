"""Forma normalizada del consumo de una llamada a Bedrock (decisión de
diseño #4, Constitución III). Cada adaptador de `services/bedrock/adapters/`
produce un `UsageRecord`; nada aguas abajo (metering, `phase_events`, el
panel de costos) vuelve a mirar la forma cruda de respuesta de un proveedor
concreto.
"""

import logging
from dataclasses import dataclass
from typing import Literal

logger = logging.getLogger(__name__)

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
    (Constitución VII), nunca estimada.

    Un campo *ausente* (`value is None`) es silencioso — es el caso normal
    de una modalidad que legítimamente no reporta esa unidad. Un campo
    *presente* pero inválido es distinto: puede ser el primer síntoma de que
    Bedrock renombró un campo o cambió su tipo — los nombres de campo que
    usan los adaptadores de `services/bedrock/adapters/` no están
    verificados contra una cuenta de AWS real (ver `config/models.yaml`).
    Ese caso se registra con `logger.warning()`, sin cambiar el valor
    devuelto (`None` sigue siendo correcto)."""
    if value is None:
        return None
    result = _coerce_present_value(value)
    if result is None:
        logger.warning(
            "coerce_units: valor presente pero inválido: %r (tipo %s). Se trata como "
            "no reportado (cost_status=no_calculable). Si esto aparece de forma "
            "sistemática, es señal de que Bedrock cambió el nombre o el tipo de un "
            "campo de uso — revisar el adaptador correspondiente.",
            value,
            type(value).__name__,
        )
    return result


def _coerce_present_value(value: object) -> int | None:
    if isinstance(value, bool):
        return None
    if isinstance(value, int):
        return value if value >= 0 else None
    if isinstance(value, float) and value.is_integer():
        return int(value) if value >= 0 else None
    return None
