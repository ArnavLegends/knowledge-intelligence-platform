"""OpenAI embedding provider adapter."""

import openai
from openai import OpenAI

from app.core.exceptions import EmbeddingProviderError
from app.core.provider_errors import provider_error
from app.services.embeddings.base import EmbeddingProvider
from app.services.embeddings.models import Embedding, EmbeddingRequest


class OpenAIEmbeddingProvider(EmbeddingProvider):
    """Adapter for OpenAI's embedding API."""

    def __init__(
        self,
        api_key: str,
        model: str = "text-embedding-3-small",
        output_dimensionality: int | None = None,
        timeout_seconds: float = 15.0,
    ) -> None:
        self._client = OpenAI(api_key=api_key, timeout=timeout_seconds, max_retries=0)
        self._default_model = model
        self._output_dimensionality = output_dimensionality

    @property
    def name(self) -> str:
        return "openai"

    def embed(self, request: EmbeddingRequest) -> list[Embedding]:
        embeddings, _ = self.embed_with_usage(request)
        return embeddings

    def embed_with_usage(
        self, request: EmbeddingRequest
    ) -> tuple[list[Embedding], int | None]:
        model = request.model or self._default_model

        texts = [inp.text for inp in request.inputs]

        try:
            options = (
                {"dimensions": self._output_dimensionality}
                if self._output_dimensionality and model.startswith("text-embedding-3-")
                else {}
            )
            response = self._client.embeddings.create(
                input=texts, model=model, **options
            )
        except openai.OpenAIError as e:
            raise provider_error(e, embedding=True) from None

        # Ensure the response is ordered properly (OpenAI usually preserves order)
        # We sort by index just to be absolutely safe.
        data_sorted = sorted(response.data, key=lambda x: x.index)

        embeddings = []
        for i, item in enumerate(data_sorted):
            inp = request.inputs[i]
            vector = item.embedding
            if (
                self._output_dimensionality
                and len(vector) != self._output_dimensionality
            ):
                raise EmbeddingProviderError(
                    "The embedding model returned an unexpected vector size."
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

        count = getattr(getattr(response, "usage", None), "prompt_tokens", None)
        return embeddings, count if type(count) is int and count >= 0 else None
