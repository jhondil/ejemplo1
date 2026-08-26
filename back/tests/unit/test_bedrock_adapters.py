"""T022 — la normalización de uso por familia de modelo produce
`(units_in, units_out, unit_kind)` correcto para cada adaptador, incluida
una respuesta con campos ausentes o malformados (Constitución III: unidades
crudas, nunca estimadas)."""

from app.services.bedrock.adapters.claude import normalize_claude_usage
from app.services.bedrock.adapters.embedding import (
    normalize_image_embedding_usage,
    normalize_text_embedding_usage,
)
from app.services.bedrock.adapters.rerank import normalize_rerank_usage
from app.services.bedrock.usage import UsageRecord


# ---------------------------------------------------------------------------
# Claude (extracción HTML, enriquecimiento visual, descomposición)
# ---------------------------------------------------------------------------


def test_claude_usage_normal():
    body = {"usage": {"input_tokens": 120, "output_tokens": 45}}
    assert normalize_claude_usage(body) == UsageRecord(units_in=120, units_out=45, unit_kind="tokens")


def test_claude_usage_campos_ausentes():
    assert normalize_claude_usage({}) == UsageRecord(units_in=None, units_out=None, unit_kind="tokens")


def test_claude_usage_campo_malformado():
    body = {"usage": {"input_tokens": "muchos", "output_tokens": -5}}
    assert normalize_claude_usage(body) == UsageRecord(units_in=None, units_out=None, unit_kind="tokens")


def test_claude_usage_no_es_dict():
    assert normalize_claude_usage({"usage": "no-es-un-dict"}) == UsageRecord(
        units_in=None, units_out=None, unit_kind="tokens"
    )


# ---------------------------------------------------------------------------
# Embedding (Nova 2 Multimodal Embeddings) — dos modalidades, dos unit_kind
# ---------------------------------------------------------------------------


def test_embedding_imagen_sin_conteo_explicito_asume_una():
    assert normalize_image_embedding_usage({"embedding": [0.1, 0.2]}) == UsageRecord(
        units_in=1, units_out=None, unit_kind="imagenes"
    )


def test_embedding_imagen_con_conteo_explicito():
    body = {"embedding": [0.1], "inputImageCount": 1}
    assert normalize_image_embedding_usage(body) == UsageRecord(units_in=1, units_out=None, unit_kind="imagenes")


def test_embedding_imagen_conteo_malformado_no_asume_uno():
    body = {"embedding": [0.1], "inputImageCount": "uno"}
    assert normalize_image_embedding_usage(body) == UsageRecord(units_in=None, units_out=None, unit_kind="imagenes")


def test_embedding_texto_normal():
    body = {"embedding": [0.1], "inputTextTokenCount": 37}
    assert normalize_text_embedding_usage(body) == UsageRecord(units_in=37, units_out=None, unit_kind="tokens")


def test_embedding_texto_campo_ausente():
    assert normalize_text_embedding_usage({"embedding": [0.1]}) == UsageRecord(
        units_in=None, units_out=None, unit_kind="tokens"
    )


# ---------------------------------------------------------------------------
# Rerank (Cohere Rerank 3.5) — factura por documento, no por token
# ---------------------------------------------------------------------------


def test_rerank_usage_normal():
    body = {"results": [{"index": 0, "relevance_score": 0.9}], "meta": {"billed_units": {"search_units": 100}}}
    assert normalize_rerank_usage(body) == UsageRecord(units_in=100, units_out=None, unit_kind="documentos")


def test_rerank_usage_sin_meta():
    assert normalize_rerank_usage({"results": []}) == UsageRecord(units_in=None, units_out=None, unit_kind="documentos")


def test_rerank_usage_meta_malformada():
    body = {"results": [], "meta": {"billed_units": {"search_units": "cien"}}}
    assert normalize_rerank_usage(body) == UsageRecord(units_in=None, units_out=None, unit_kind="documentos")
