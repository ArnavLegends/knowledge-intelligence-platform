"""Vector store manager that selects and hides the configured provider."""

from hashlib import sha256

from app.core.config import Settings
from app.core.config import settings as default_settings
from app.core.exceptions import AppException
from app.services.vector_store.base import VectorStoreProvider
from app.services.vector_store.providers.chroma import ChromaVectorStoreProvider


class VectorStoreManager:
    """Gateway that exposes a provider-agnostic vector store interface."""

    def __init__(
        self,
        settings: Settings | None = None,
        provider: VectorStoreProvider | None = None,
    ) -> None:
        self._settings = settings or default_settings
        self._provider = provider or self._create_provider(self._settings)

    @property
    def provider(self) -> VectorStoreProvider:
        """Access the underlying provider."""
        return self._provider

    @staticmethod
    def _create_provider(settings: Settings) -> VectorStoreProvider:
        provider_name = settings.vector_store_provider.strip().lower()
        collection_name = configured_collection_name(settings)
        if provider_name == "chroma":
            return ChromaVectorStoreProvider(
                collection_name=collection_name,
                persist_directory=settings.vector_store_persist_directory,
                embedding_dimensions=settings.embedding_dimensions,
            )
        elif provider_name == "qdrant":
            from app.services.vector_store.providers.qdrant import (
                QdrantVectorStoreProvider,
            )

            return QdrantVectorStoreProvider(
                collection_name=collection_name,
                url=settings.qdrant_url,
                api_key=settings.qdrant_api_key,
                timeout_seconds=settings.qdrant_timeout_seconds,
                embedding_dimensions=settings.embedding_dimensions,
            )
        raise AppException(
            f"Unsupported vector store provider: {provider_name}",
            code="unsupported_vector_store_provider",
            status_code=500,
        )


def configured_collection_name(settings: Settings) -> str:
    """Use one immutable collection identity for all configured index operations."""
    base = (
        settings.qdrant_collection
        if settings.vector_store_provider.strip().lower() == "qdrant"
        else settings.vector_store_collection
    )
    schema = "v2"
    if settings.embedding_provider.strip().lower() == "local_onnx":
        revision = sha256(settings.embedding_cache_revision.encode()).hexdigest()[:8]
        schema = f"local_bge_{revision}"
    identity = ":".join(
        (
            base,
            settings.embedding_provider.strip().lower(),
            settings.embedding_model.strip(),
            str(settings.embedding_dimensions),
            schema,
        )
    )
    digest = sha256(identity.encode()).hexdigest()[:16]
    return f"{base[:32]}_{schema}_{settings.embedding_dimensions}_{digest}"
