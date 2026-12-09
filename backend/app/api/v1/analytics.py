"""Direct deterministic structured-data analytics API endpoints."""

from typing import Annotated

from fastapi import APIRouter, Depends, Query

from app.core.workspace import get_workspace_id
from app.core.workspace_registry import get_workspace_registry
from app.services.analytics.models import AnalyticsRequest, AnalyticsResult
from app.services.analytics.service import run_retained_analytics
from app.services.documents.jobs import IngestionJobs, get_ingestion_jobs
from app.services.documents.metadata_store import (
    DocumentMetadataStore,
    get_document_metadata_store,
)
from app.services.documents.storage import LocalDocumentStorage, get_document_storage
from app.services.intelligence.execution import ExecutionRecord

router = APIRouter(prefix="/analytics", tags=["analytics"])
Workspace = Annotated[str, Depends(get_workspace_id)]
Jobs = Annotated[IngestionJobs, Depends(get_ingestion_jobs)]


@router.get("/datasets")
def list_datasets(
    workspace_id: Workspace,
    jobs: Jobs,
    limit: Annotated[int, Query(ge=1, le=200)] = 100,
    offset: Annotated[int, Query(ge=0)] = 0,
) -> list[dict]:
    return jobs.datasets(workspace_id, limit, offset)


@router.post("/run", response_model=AnalyticsResult)
def run_analytics(
    payload: AnalyticsRequest,
    workspace_id: Workspace,
    metadata_store: Annotated[
        DocumentMetadataStore, Depends(get_document_metadata_store)
    ],
    storage: Annotated[LocalDocumentStorage, Depends(get_document_storage)],
    jobs: Jobs,
) -> AnalyticsResult:
    """Execute a deterministic read-only analytical operation on a source generation."""
    result = run_retained_analytics(
        payload, workspace_id, metadata_store, storage, jobs
    )
    record = ExecutionRecord(
        intent="analytics",
        strategy=payload.operation,
        status="complete" if result.is_complete else "partial",
        selected_document_ids=[result.document_id],
        attempted_document_ids=[result.document_id],
        document_generations={result.document_id: result.source_generation or ""},
        calculation_ids=[result.calculation_id],
        limitations=result.warnings,
    )
    get_workspace_registry().save_history(
        workspace_id,
        record.execution_id,
        "analytics_execution",
        record.model_dump(mode="json"),
    )
    return result.model_copy(update={"execution": record})
