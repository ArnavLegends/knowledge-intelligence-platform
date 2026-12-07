"""Application configuration loaded from environment variables and .env files."""

from dataclasses import dataclass, replace
from typing import Literal, Self

from pydantic import model_validator
from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    """Central application settings for the Knowledge Intelligence Platform."""

    model_config = SettingsConfigDict(
        env_file=".env",
        env_file_encoding="utf-8",
        extra="ignore",
    )

    app_name: str = "Knowledge Intelligence Platform"
    app_version: str = "2.0.0"
    environment: str = "development"
    debug: bool = False
    log_level: str = "INFO"
    llm_provider: str = "openai"
    llm_model: str = "gpt-4o-mini"
    llm_api_key: str = ""
    max_upload_bytes: int = 10_485_760  # 10 MiB cloud default
    deployment_profile: Literal["cloud", "local"] = "cloud"
    chunk_size: int = 1000
    chunk_overlap: int = 200
    embedding_provider: str = "openai"
    embedding_model: str = "text-embedding-3-small"
    embedding_dimensions: int = 768
    vector_store_provider: str = "chroma"
    vector_store_collection: str = "knowledge_base"
    vector_store_persist_directory: str = "./.chroma_data"
    qdrant_url: str | None = None
    qdrant_api_key: str | None = None
    qdrant_collection: str = "knowledge_base"
    qdrant_timeout_seconds: float = 10.0
    max_documents_per_workspace: int = 50
    max_chunks_per_workspace: int = 5000
    max_workspace_bytes: int = 50 * 1024 * 1024
    retrieval_default_top_k: int = 5
    retrieval_default_threshold: float | None = None
    # Cache configuration
    embedding_cache_capacity: int = 256
    search_cache_capacity: int = 256
    search_cache_ttl_seconds: float = 60.0
    # Timeout configuration (seconds)
    embedding_timeout_seconds: float = 15.0
    llm_timeout_seconds: float = 30.0
    # Thread-pool executor for offloading blocking I/O from the event loop
    retrieval_executor_workers: int = 4
    rag_prompt_version: str = "v1"
    rag_empty_context_message: str = (
        "I could not find relevant information in the knowledge "
        "base to answer your question."
    )
    feedback_webhook_url: str | None = None
    feedback_webhook_token: str | None = None
    feedback_transport_method: str = "POST"
    admin_api_key: str | None = None
    enable_direct_llm_endpoint: bool = False
    workspace_auth_enforce: bool = True
    allow_local_provisioning: bool = False
    dev_startup_id: str = ""
    workspace_db_path: str = "./.data/kip_workspaces.db"
    # Stage B Document Persistence Settings
    document_storage_dir: str = "./.data/document_store"
    # Stage E Advanced Retrieval Settings
    enable_hybrid_retrieval: bool = False
    enable_reranking: bool = False
    reranker_model: str = "cross-encoder/ms-marco-MiniLM-L-6-v2"

    @model_validator(mode="after")
    def validate_chunking(self) -> Self:
        if self.chunk_size <= 0:
            raise ValueError("chunk_size must be strictly greater than 0")
        if self.chunk_overlap < 0:
            raise ValueError("chunk_overlap must be non-negative")
        if self.chunk_overlap >= self.chunk_size:
            raise ValueError("chunk_overlap must be strictly less than chunk_size")
        return self


settings = Settings()


@dataclass(frozen=True)
class CapacityProfile:
    """Validated resource ceilings for cloud vs local deployment profiles."""

    name: str
    max_upload_bytes: int
    max_workspace_bytes: int
    max_documents: int
    max_chunks: int
    max_top_k: int
    max_evidence_items: int
    max_input_tokens: int
    max_output_tokens: int
    max_agent_rounds: int
    max_agent_retrievals: int
    max_agent_deadline_seconds: float


CLOUD_PROFILE = CapacityProfile(
    name="cloud",
    max_upload_bytes=10 * 1024 * 1024,
    max_workspace_bytes=50 * 1024 * 1024,
    max_documents=50,
    max_chunks=5000,
    max_top_k=10,
    max_evidence_items=30,
    max_input_tokens=16384,
    max_output_tokens=4096,
    max_agent_rounds=6,
    max_agent_retrievals=8,
    max_agent_deadline_seconds=90.0,
)

LOCAL_PROFILE = CapacityProfile(
    name="local",
    max_upload_bytes=100 * 1024 * 1024,
    max_workspace_bytes=1024 * 1024 * 1024,
    max_documents=200,
    max_chunks=20000,
    max_top_k=20,
    max_evidence_items=100,
    max_input_tokens=65536,
    max_output_tokens=8192,
    max_agent_rounds=10,
    max_agent_retrievals=8,
    max_agent_deadline_seconds=180.0,
)


def get_capacity_profile(settings_obj: Settings | None = None) -> CapacityProfile:
    """Return the active CapacityProfile for the configured deployment_profile."""
    active = settings_obj or settings
    profile = LOCAL_PROFILE if active.deployment_profile == "local" else CLOUD_PROFILE
    limits = {
        "max_upload_bytes": "max_upload_bytes",
        "max_workspace_bytes": "max_workspace_bytes",
        "max_documents": "max_documents_per_workspace",
        "max_chunks": "max_chunks_per_workspace",
    }
    return replace(
        profile,
        **{
            key: min(getattr(profile, key), max(1, getattr(active, setting)))
            for key, setting in limits.items()
            if setting in active.model_fields_set
        },
    )


def get_settings() -> Settings:
    return settings
