"""Adaptador de normalización de uso — Cohere Rerank 3.5 (Bedrock). Decisión
de diseño #4.

El rerank no habla de tokens en absoluto: factura por documento reordenado
(`unit_kind='documentos'`) — `config/pricing.yaml` declara la tarifa bajo esa
unidad. Cohere reporta el conteo facturado en `meta.billed_units.search_units`
de la respuesta.
"""

from app.services.bedrock.usage import UsageRecord, coerce_units


def normalize_rerank_usage(response_body: dict) -> UsageRecord:
    meta = response_body.get("meta")
    billed_units = meta.get("billed_units") if isinstance(meta, dict) else None
    units_in = coerce_units(billed_units.get("search_units")) if isinstance(billed_units, dict) else None
    return UsageRecord(units_in=units_in, units_out=None, unit_kind="documentos")
