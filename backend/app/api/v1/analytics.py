"""Direct deterministic structured-data analytics API endpoint."""

from __future__ import annotations

from typing import Annotated

from fastapi import APIRouter, Depends, HTTPException

from app.core.workspace import get_workspace_id
from app.services.analytics import AnalyticsResult, StructuredDataEngine
from app.services.analytics.models import AnalyticsRequest
from app.services.documents.metadata_store import (
    DocumentMetadataStore,
    get_document_metadata_store,
)
from app.services.documents.storage import LocalDocumentStorage, get_document_storage

router = APIRouter(prefix="/analytics", tags=["analytics"])


@router.post("/run", response_model=AnalyticsResult)
def run_analytics(
    payload: AnalyticsRequest,
    workspace_id: Annotated[str, Depends(get_workspace_id)],
    metadata_store: Annotated[
        DocumentMetadataStore, Depends(get_document_metadata_store)
    ],
    storage: Annotated[LocalDocumentStorage, Depends(get_document_storage)],
) -> AnalyticsResult:
    """Execute a deterministic read-only analytical operation on a dataset."""
    doc = metadata_store.get_document(payload.document_id, workspace_id)
    if not doc or doc["status"] != "active":
        raise HTTPException(
            status_code=404,
            detail="Dataset not found or not authorized in this workspace.",
        )

    filename = doc["filename"]
    try:
        raw_bytes = storage.read_file(
            workspace_id, payload.document_id, filename, file_path=doc["file_path"]
        )
    except FileNotFoundError as exc:
        raise HTTPException(
            status_code=404,
            detail="The dataset source is unavailable. Re-upload the original file.",
        ) from exc
    return StructuredDataEngine().run(payload, raw_bytes, filename)
