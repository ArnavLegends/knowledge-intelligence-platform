"""Validated domain models for the bounded agentic engine."""

from __future__ import annotations

from enum import StrEnum
from typing import Annotated, Literal

from pydantic import BaseModel, ConfigDict, Field

from app.services.agents.blocks import ResponseBlock
from app.services.analytics.models import AnalyticsRequest, AnalyticsResult
from app.services.intelligence.execution import ExecutionRecord


class ExecutionProfile(StrEnum):
    """Resource-consumption execution profiles separate from workflow modes."""

    QUICK = "quick"
    INTELLIGENT = "intelligent"
    DEEP_RESEARCH = "deep_research"


class AgentMode(StrEnum):
    """Supported knowledge intelligence workflow modes."""

    AGENTIC_RESEARCH = "agentic_research"
    MULTI_DOC_COMPARISON = "multi_doc_comparison"
    CONTRADICTION_ANALYSIS = "contradiction_analysis"
    EVIDENCE_BRIEF = "evidence_brief"
    DOCUMENT_SUMMARY = "document_summary"
    DOCUMENT_ASSESSMENT = "document_assessment"
    CORPUS_OVERVIEW = "corpus_overview"
    FACTUAL_QA = "factual_qa"


class AgentState(StrEnum):
    """Explicit bounded agent state machine states."""

    INITIALIZE = "INITIALIZE"
    SELECT_ACTION = "SELECT_ACTION"
    VALIDATE_ACTION = "VALIDATE_ACTION"
    EXECUTE_TOOL = "EXECUTE_TOOL"
    UPDATE_EVIDENCE = "UPDATE_EVIDENCE"
    SYNTHESIZE = "SYNTHESIZE"
    VALIDATE_OUTPUT = "VALIDATE_OUTPUT"
    COMPLETE = "COMPLETE"
    PARTIAL = "PARTIAL"
    FAILED = "FAILED"


class AgentStatus(StrEnum):
    """Final execution outcome status."""

    COMPLETE = "complete"
    PARTIAL = "partial"
    FAILED = "failed"


class ListDocumentsAction(BaseModel):
    """List authorized documents in the current workspace."""

    model_config = ConfigDict(extra="forbid")

    tool: Literal["list_documents"]
    rationale: str = Field(default="", max_length=300)


class SearchKnowledgeAction(BaseModel):
    """Semantic search across authorized workspace documents."""

    model_config = ConfigDict(extra="forbid")

    tool: Literal["search_knowledge"]
    query: str = Field(..., min_length=1, max_length=500)
    top_k: int = Field(default=5, ge=1, le=5)
    rationale: str = Field(default="", max_length=300)


class SearchDocumentAction(BaseModel):
    """Targeted semantic search within a single authorized document."""

    model_config = ConfigDict(extra="forbid")

    tool: Literal["search_document"]
    document_id: str = Field(..., min_length=1, max_length=128)
    query: str = Field(..., min_length=1, max_length=500)
    top_k: int = Field(default=5, ge=1, le=5)
    rationale: str = Field(default="", max_length=300)


class InspectEvidenceAction(BaseModel):
    """Inspect previously collected evidence references in the ledger."""

    model_config = ConfigDict(extra="forbid")

    tool: Literal["inspect_evidence"]
    evidence_ids: list[str] = Field(..., min_length=1, max_length=5)
    rationale: str = Field(default="", max_length=300)


class InspectDatasetAction(BaseModel):
    """Inspect schema and row count of an authorized tabular dataset."""

    model_config = ConfigDict(extra="forbid")

    tool: Literal["inspect_dataset"]
    document_id: str = Field(..., min_length=1, max_length=128)
    sheet_name: str | None = Field(default=None, max_length=128)
    rationale: str = Field(default="", max_length=300)


class AggregateDataAction(BaseModel):
    """Run deterministic aggregation (sum, mean, min, max, count) on a column."""

    model_config = ConfigDict(extra="forbid")

    tool: Literal["aggregate_data"]
    document_id: str = Field(..., min_length=1, max_length=128)
    column: str = Field(..., min_length=1, max_length=128)
    op: Literal["sum", "mean", "min", "max", "count"]
    sheet_name: str | None = Field(default=None, max_length=128)
    rationale: str = Field(default="", max_length=300)


class GroupByAction(BaseModel):
    """Run deterministic group-by aggregation on an authorized dataset."""

    model_config = ConfigDict(extra="forbid")

    tool: Literal["group_by"]
    document_id: str = Field(..., min_length=1, max_length=128)
    group_col: str = Field(..., min_length=1, max_length=128)
    value_col: str = Field(..., min_length=1, max_length=128)
    op: Literal["sum", "mean", "min", "max", "count"]
    sheet_name: str | None = Field(default=None, max_length=128)
    rationale: str = Field(default="", max_length=300)


class FinishAction(BaseModel):
    """Signal that sufficient evidence has been gathered to synthesize."""

    model_config = ConfigDict(extra="forbid")

    tool: Literal["finish"]
    rationale: str = Field(default="", max_length=300)


class AnalyzeDatasetAction(AnalyticsRequest):
    tool: Literal["analyze_dataset"]
    rationale: str = Field(default="", max_length=300)


AgentAction = Annotated[
    ListDocumentsAction
    | SearchKnowledgeAction
    | SearchDocumentAction
    | InspectEvidenceAction
    | InspectDatasetAction
    | AggregateDataAction
    | GroupByAction
    | AnalyzeDatasetAction
    | FinishAction,
    Field(discriminator="tool"),
]


class AgentRequest(BaseModel):
    """API request payload for bounded agentic execution."""

    model_config = ConfigDict(extra="forbid")

    task: str = Field(..., min_length=3, max_length=2000)
    mode: AgentMode = Field(default=AgentMode.AGENTIC_RESEARCH)
    profile: ExecutionProfile = Field(default=ExecutionProfile.INTELLIGENT)
    document_ids: list[str] | None = Field(default=None, max_length=2000)
    summary_style: Literal["individual", "combined"] = "individual"
    analytics_only: bool = False
    max_steps: int | None = Field(default=None, ge=1, le=10)
    session_history: list[dict[str, str]] | None = Field(default=None, max_length=10)


class TraceEvent(BaseModel):
    """Sanitized, serializable execution trace event."""

    step: int = Field(ge=0)
    state: str
    event: str
    detail: str = ""
    duration_ms: float | None = None
    result_count: int | None = None


class EvidenceItemOut(BaseModel):
    """Authorized evidence record returned to the caller."""

    evidence_id: str
    document_id: str
    filename: str
    chunk_id: str
    chunk_index: int | None = None
    content: str
    score: float | None = None
    action_ref: str
    metadata: dict[str, str | int] = Field(default_factory=dict)


class ExecutionMetrics(BaseModel):
    """Execution telemetry and resource accounting."""

    duration_ms: float
    model_calls: int
    retrieval_calls: int
    tool_calls: int
    evidence_count: int
    prompt_tokens: int | None = None
    completion_tokens: int | None = None
    total_tokens: int | None = None
    token_usage_available: bool = False
    estimated_input_tokens: int | None = None
    context_truncated: bool = False
    profile: str = "intelligent"


class AgentResponse(BaseModel):
    """Structured response from POST /api/v1/agents/run."""

    run_id: str
    mode: AgentMode
    status: AgentStatus
    report: str
    structured_sections: dict[str, str] = Field(default_factory=dict)
    blocks: list[ResponseBlock] = Field(default_factory=list)
    evidence: list[EvidenceItemOut] = Field(default_factory=list)
    trace: list[TraceEvent] = Field(default_factory=list)
    execution_metrics: ExecutionMetrics
    stopping_reason: str
    warnings: list[str] = Field(default_factory=list)
    selected_document_ids: list[str] = Field(default_factory=list)
    examined_document_ids: list[str] = Field(default_factory=list)
    uncovered_document_ids: list[str] = Field(default_factory=list)
    calculations: list[AnalyticsResult] = Field(default_factory=list)
    execution: ExecutionRecord | None = None
