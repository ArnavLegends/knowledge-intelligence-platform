"""Opt-in CPU BGE adapter. Model files must be provisioned explicitly."""

import threading
from pathlib import Path

import numpy as np

from app.core.exceptions import EmbeddingProviderError
from app.services.embeddings.base import EmbeddingProvider
from app.services.embeddings.models import Embedding, EmbeddingInput, EmbeddingRequest

MODEL = "BAAI/bge-small-en-v1.5"
QUERY_PREFIX = "Represent this sentence for searching relevant passages: "
_MAX_CPU_BATCH = 16


class LocalOnnxEmbeddingProvider(EmbeddingProvider):
    def __init__(
        self,
        model_directory: str,
        model: str,
        dimensions: int,
        cpu_threads: int = 2,
    ) -> None:
        if model != MODEL or dimensions != 384:
            raise EmbeddingProviderError(
                "Local embeddings require BAAI/bge-small-en-v1.5 and 384 dimensions.",
                code="local_embedding_configuration",
            )
        self._directory = (
            Path(model_directory).expanduser() if model_directory else None
        )
        self._threads = cpu_threads
        self._guard = threading.Lock()
        self._model = None

    @property
    def name(self) -> str:
        return "local_onnx"

    def _load(self):
        if self._model is not None:
            return self._model
        directory = self._directory
        if not directory or not all(
            (directory / name).is_file() for name in ("model.onnx", "tokenizer.json")
        ):
            raise EmbeddingProviderError(
                "Local embedding files are unavailable. "
                "Set EMBEDDING_LOCAL_MODEL_DIRECTORY.",
                code="local_embedding_unavailable",
            )
        try:
            import onnxruntime
            from tokenizers import Tokenizer

            tokenizer = Tokenizer.from_file(str(directory / "tokenizer.json"))
            tokenizer.enable_truncation(max_length=512)
            tokenizer.enable_padding(pad_id=0, pad_token="[PAD]")
            options = onnxruntime.SessionOptions()
            options.intra_op_num_threads = self._threads
            options.inter_op_num_threads = 1
            session = onnxruntime.InferenceSession(
                str(directory / "model.onnx"),
                sess_options=options,
                providers=["CPUExecutionProvider"],
            )
        except Exception:
            raise EmbeddingProviderError(
                "Local embedding runtime could not load the configured model.",
                code="local_embedding_unavailable",
            ) from None
        self._model = tokenizer, session
        return self._model

    def embed(self, request: EmbeddingRequest) -> list[Embedding]:
        if request.model and request.model != MODEL:
            raise EmbeddingProviderError(
                "The requested model is not configured for this index."
            )
        prefix = QUERY_PREFIX if request.purpose == "query" else ""
        result = []
        for start in range(0, len(request.inputs), _MAX_CPU_BATCH):
            result.extend(
                self._embed_batch(
                    request.inputs[start : start + _MAX_CPU_BATCH], prefix
                )
            )
        return result

    def _embed_batch(
        self, inputs: list[EmbeddingInput], prefix: str
    ) -> list[Embedding]:
        with self._guard:
            tokenizer, session = self._load()
            try:
                encoded = tokenizer.encode_batch(
                    [prefix + item.text for item in inputs]
                )
                arrays = {
                    "input_ids": np.array(
                        [item.ids for item in encoded], dtype=np.int64
                    ),
                    "attention_mask": np.array(
                        [item.attention_mask for item in encoded], dtype=np.int64
                    ),
                    "token_type_ids": np.array(
                        [item.type_ids for item in encoded], dtype=np.int64
                    ),
                }
                output = session.run(
                    None,
                    {item.name: arrays[item.name] for item in session.get_inputs()},
                )[0]
            except Exception:
                raise EmbeddingProviderError(
                    "Local embeddings could not process the input.",
                    code="local_embedding_failed",
                ) from None
        vectors = output[:, 0, :] if output.ndim == 3 else output
        if vectors.shape != (len(inputs), 384) or not np.isfinite(vectors).all():
            raise EmbeddingProviderError(
                "The local model returned incompatible embeddings."
            )
        norms = np.linalg.norm(vectors, axis=1, keepdims=True)
        vectors = vectors / np.maximum(norms, 1e-12)
        return [
            Embedding(
                source_id=item.source_id,
                metadata=item.metadata.copy(),
                vector=vector.tolist(),
                dimensions=384,
                model=MODEL,
                provider=self.name,
            )
            for item, vector in zip(inputs, vectors, strict=True)
        ]
