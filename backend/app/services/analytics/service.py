"""Resolve workspace-authorized dataset sources independently of vector readiness."""

from app.core.exceptions import NotFoundError
from app.services.analytics.engine import StructuredDataEngine
from app.services.analytics.models import AnalyticsRequest, AnalyticsResult
from app.services.documents.jobs import IngestionJobs, get_ingestion_jobs
from app.services.documents.metadata_store import (
    DocumentMetadataStore,
    get_document_metadata_store,
)
from app.services.documents.storage import LocalDocumentStorage, get_document_storage


def run_retained_analytics(
    payload: AnalyticsRequest,
    workspace_id: str,
    metadata_store: DocumentMetadataStore | None = None,
    storage: LocalDocumentStorage | None = None,
    jobs: IngestionJobs | None = None,
) -> AnalyticsResult:
    metadata_store = metadata_store or get_document_metadata_store()
    storage = storage or get_document_storage()
    document_id = payload.document_id
    source = metadata_store.get_document(document_id, workspace_id)
    if source is None:
        source = (jobs or get_ingestion_jobs()).get_dataset(workspace_id, document_id)
    if source is None or source.get("status", "active") != "active":
        raise NotFoundError("Dataset not found or not authorized in this workspace.")
    filename = source["filename"]
    generation = source.get("content_hash") or document_id
    try:
        with storage.open_file(
            workspace_id, document_id, filename, file_path=source["file_path"]
        ) as handle:
            result = StructuredDataEngine((workspace_id, document_id, generation)).run(
                payload, handle, filename
            )
    except FileNotFoundError as exc:
        raise NotFoundError(
            "The dataset source is unavailable. Re-upload the original file."
        ) from exc
    return result.model_copy(
        update={
            "source_generation": generation,
            "source_version": source.get("active_version", 1),
        }
    )
