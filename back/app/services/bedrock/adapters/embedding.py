"""Adaptador de normalización de uso — modelo de embedding (Nova 2
Multimodal Embeddings). Decisión de diseño #4.

A diferencia de Claude o el rerank, este slot factura de dos formas
distintas según qué modalidad se embebió en la llamada — `config/pricing.yaml`
declara tarifa tanto para `tokens` (texto) como para `imagenes` (imagen),
bajo el mismo slot `embedding`. El llamador ya sabe qué modalidad invocó
(Módulo 2 llama por separado a `embed_image`/`embed_text`), así que aquí hay
una función normalizadora por modalidad en vez de una que adivine el
`unit_kind` a partir de la forma de la respuesta.
"""

from app.services.bedrock.usage import UsageRecord, coerce_units


def normalize_image_embedding_usage(response_body: dict) -> UsageRecord:
    """Una llamada de embedding de imagen no reporta tokens — se factura por
    imagen procesada (`unit_kind='imagenes'`). Si el proveedor no incluye un
    conteo explícito, se asume 1 imagen por llamada (siempre se invoca con
    una sola imagen — Módulo 2); un valor explícito pero inválido (negativo,
    de otro tipo) se normaliza a `None`, nunca a la suposición de 1, porque
    ahí sí hubo un dato y era malo."""
    if "inputImageCount" in response_body:
        units_in = coerce_units(response_body.get("inputImageCount"))
    else:
        units_in = 1
    return UsageRecord(units_in=units_in, units_out=None, unit_kind="imagenes")


def normalize_text_embedding_usage(response_body: dict) -> UsageRecord:
    """Una llamada de embedding de texto factura por token de entrada
    (`unit_kind='tokens'`); no hay "unidades de salida" facturables aparte
    del vector — `units_out` siempre `None`."""
    units_in = coerce_units(response_body.get("inputTextTokenCount"))
    return UsageRecord(units_in=units_in, units_out=None, unit_kind="tokens")
