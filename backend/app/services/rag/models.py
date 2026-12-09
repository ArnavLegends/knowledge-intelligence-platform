"""RAG domain models."""

from typing import Any, Literal

from pydantic import BaseModel, Field

from app.services.intelligence.execution import ExecutionRecord


class RAGRequest(BaseModel):
    """A request to generate an answer using retrieved context within a workspace."""

    query: str
    synthesis_question: str | None = None
    adaptive_retrieval: bool = False
    profile: Literal["quick", "intelligent", "deep"] = "intelligent"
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
    execution: ExecutionRecord | None = None
