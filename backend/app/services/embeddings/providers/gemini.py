"""Gemini embedding provider adapter."""

import math

from google import genai
from google.genai import types

from app.core.exceptions import EmbeddingProviderError
from app.core.provider_errors import provider_error
from app.services.embeddings.base import EmbeddingProvider
from app.services.embeddings.models import Embedding, EmbeddingRequest

# Default per-request HTTP timeout for Gemini embedding calls (seconds)
_DEFAULT_TIMEOUT_S: float = 15.0


class GeminiEmbeddingProvider(EmbeddingProvider):
    """Adapter for Google Gemini's embedding API with configurable dimensionality."""

    def __init__(
        self,
        api_key: str,
        model: str = "gemini-embedding-2",
        output_dimensionality: int | None = None,
        client: object | None = None,
        timeout_seconds: float = _DEFAULT_TIMEOUT_S,
    ) -> None:
        if not api_key and client is None:
            raise EmbeddingProviderError(
                "Embedding API key is not configured for Gemini."
            )
        if client is not None:
            self._client = client
        else:
            http_opts = types.HttpOptions(
                timeout=int(timeout_seconds * 1000),
                retry_options=types.HttpRetryOptions(attempts=1),
            )
            self._client = genai.Client(api_key=api_key, http_options=http_opts)
        self._default_model = model
        self._output_dimensionality = output_dimensionality

    @property
    def name(self) -> str:
        return "gemini"

    def embed(self, request: EmbeddingRequest) -> list[Embedding]:
        embeddings, _ = self.embed_with_usage(request)
        return embeddings

    def embed_with_usage(
        self, request: EmbeddingRequest
    ) -> tuple[list[Embedding], int | None]:
        model = request.model or self._default_model
        if not request.inputs:
            return [], None

        contents = [
            types.Content(parts=[types.Part.from_text(text=inp.text)])
            for inp in request.inputs
        ]

        embed_config = None
        if self._output_dimensionality:
            try:
                embed_config = types.EmbedContentConfig(
                    output_dimensionality=self._output_dimensionality
                )
            except Exception:
                embed_config = {"output_dimensionality": self._output_dimensionality}

        try:
            kwargs = {"model": model, "contents": contents}
            if embed_config is not None:
                kwargs["config"] = embed_config

            response = self._client.models.embed_content(**kwargs)
        except Exception as e:
            raise provider_error(e, embedding=True) from None

        if not response.embeddings or len(response.embeddings) != len(request.inputs):
            num_embeds = len(response.embeddings) if response.embeddings else 0
            raise EmbeddingProviderError(
                f"Gemini embedding returned incorrect number of results. "
                f"Expected {len(request.inputs)}, got {num_embeds}."
            )

        embeddings = []
        for i, item in enumerate(response.embeddings):
            inp = request.inputs[i]
            vector = item.values

            # Validate vector dimensionality if configured
            if (
                self._output_dimensionality
                and len(vector) != self._output_dimensionality
            ):
                raise EmbeddingProviderError(
                    f"Gemini embedding dimension mismatch: expected "
                    f"{self._output_dimensionality}, got {len(vector)}."
                )

            embeddings.append(
                Embedding(
                    source_id=inp.source_id,
                    vector=vector,
                    dimensions=len(vector),
                    metadata=inp.metadata.copy(),
                    provider=self.name,
                    model=model,
                )
            )

        counts = [
            getattr(getattr(item, "statistics", None), "token_count", None)
            for item in response.embeddings
        ]
        tokens = (
            sum(map(math.ceil, counts))
            if all(
                isinstance(count, (int, float)) and math.isfinite(count) and count >= 0
                for count in counts
            )
            else None
        )
        return embeddings, tokens
