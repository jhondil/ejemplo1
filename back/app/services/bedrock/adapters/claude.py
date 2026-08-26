"""Adaptador de normalización de uso — familia Claude (Bedrock Anthropic
Messages API vía `invoke_model`). Usado por el nivel 3 de la cascada de
extracción, el enriquecimiento visual y la descomposición de consulta
(research.md §"Asignación de modelo por fase") — los tres slots que
`config/models.yaml` asigna a un modelo Claude.

Decisión de diseño #4, Constitución III: siempre `unit_kind='tokens'`.
"""

from app.services.bedrock.usage import UsageRecord, coerce_units


def normalize_claude_usage(response_body: dict) -> UsageRecord:
    """`response_body` es el `dict` ya parseado que devuelve
    `BedrockClient.invoke_model()`. La Messages API de Anthropic en Bedrock
    reporta el consumo en `response_body['usage']['input_tokens'/'output_tokens']`.
    Un campo ausente o de tipo inesperado se normaliza a `None` — nunca
    lanza — para que la fase quede `cost_status=no_calculable` en vez de
    tumbar la llamada que sí tuvo éxito (Constitución VII)."""
    usage = response_body.get("usage")
    if not isinstance(usage, dict):
        usage = {}
    return UsageRecord(
        units_in=coerce_units(usage.get("input_tokens")),
        units_out=coerce_units(usage.get("output_tokens")),
        unit_kind="tokens",
    )
