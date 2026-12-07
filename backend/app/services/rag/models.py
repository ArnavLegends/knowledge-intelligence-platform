"""RAG domain models."""

from typing import Any

from pydantic import BaseModel, Field


class RAGRequest(BaseModel):
    """A request to generate an answer using retrieved context within a workspace."""

    query: str
    workspace_id: str = "default"
    top_k: int | None = None
    threshold: float | None = None
    document_ids: list[str] | None = None


class ContextItem(BaseModel):
    """A retrieved source chunk used as context for generation."""

    chunk_id: str
    document_id: str | None = None
    filename: str | None = None
    text: str
    rank: int
    score: float | None = None
    metadata: dict[str, Any] = Field(default_factory=dict)


class RAGResponse(BaseModel):
    """The generated answer with provenance information."""

    answer: str
    sources: list[ContextItem]
    retrieve_ms: float | None = None
    generate_ms: float | None = None
