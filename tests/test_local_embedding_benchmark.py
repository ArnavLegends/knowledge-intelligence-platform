"""Regression test for the local embedding benchmark's ranking metrics."""

import pytest
from evaluation.run_local_embedding_benchmark import ranking_metrics

from app.core.exceptions import EmbeddingProviderError
from app.services.embeddings.models import EmbeddingInput, EmbeddingRequest
from app.services.embeddings.providers.local_onnx import (
    MODEL,
    LocalOnnxEmbeddingProvider,
)


def test_ranking_metrics_distinguish_first_relevant_from_relevance_coverage():
    measured = ranking_metrics(
        [(["b", "a", "x", "c"], {"a", "c"}), (["x", "b", "c"], {"d"})]
    )
    assert measured == pytest.approx(
        {
            "mrr": 0.25,
            "hit_at_1": 0,
            "hit_at_3": 0.5,
            "hit_at_5": 0.5,
            "recall_at_5": 0.5,
        }
    )


def test_local_provider_discloses_corrupt_model_without_runtime_details(tmp_path):
    tokenizers = pytest.importorskip("tokenizers")
    pytest.importorskip("onnxruntime")
    tokenizer = tokenizers.Tokenizer(
        tokenizers.models.WordLevel({"[UNK]": 0}, unk_token="[UNK]")
    )
    tokenizer.save(str(tmp_path / "tokenizer.json"))
    (tmp_path / "model.onnx").write_bytes(b"Invalid private model payload")
    provider = LocalOnnxEmbeddingProvider(str(tmp_path), MODEL, 384)
    with pytest.raises(EmbeddingProviderError) as error:
        provider.embed(
            EmbeddingRequest(inputs=[EmbeddingInput(source_id="1", text="Test run")])
        )
    assert error.value.code == "local_embedding_unavailable"
    assert str(tmp_path) not in str(error.value)
