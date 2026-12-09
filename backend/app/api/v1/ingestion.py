"""Workspace-authenticated persistent ingestion and storage capacity endpoints."""

import json
from typing import Annotated, Literal

from fastapi import APIRouter, Depends, File, Form, Query, Request, UploadFile
from pydantic import BaseModel, Field

from app.api.v1.documents import run_document_operation
from app.core.exceptions import DocumentValidationError
from app.core.workspace import get_workspace_id
from app.services.documents.jobs import BatchUpload, IngestionJobs, get_ingestion_jobs

router = APIRouter(tags=["ingestion"])
Workspace = Annotated[str, Depends(get_workspace_id)]
Jobs = Annotated[IngestionJobs, Depends(get_ingestion_jobs)]


class SelectedFiles(BaseModel):
    file_ids: list[str] = Field(default_factory=list, max_length=100)


@router.post("/ingestion/batches", status_code=202)
async def submit_batch(
    workspace: Workspace,
    jobs: Jobs,
    files: Annotated[list[UploadFile], File()],
    ocr: Annotated[bool, Form()] = False,
    ocr_language: Annotated[str, Form(max_length=32)] = "eng",
    include_notes: Annotated[bool, Form()] = True,
) -> dict:
    items = [BatchUpload(file.filename, file.content_type, file.file) for file in files]

    def submit():
        return jobs.submit(
            workspace,
            items,
            ocr=ocr,
            ocr_language=ocr_language,
            include_notes=include_notes,
        )

    return await run_document_operation(submit)


@router.get("/ingestion/batches")
def list_batches(
    workspace: Workspace,
    jobs: Jobs,
    limit: Annotated[int, Query(ge=1, le=100)] = 10,
    offset: Annotated[int, Query(ge=0)] = 0,
) -> list[dict]:
    return jobs.list_batches(workspace, limit, offset)


@router.get("/ingestion/batches/{batch_id}")
def get_batch(workspace: Workspace, jobs: Jobs, batch_id: str) -> dict:
    return jobs.get_batch(workspace, batch_id)


@router.post("/ingestion/batches/{batch_id}/{action}")
def manage_batch(
    workspace: Workspace,
    jobs: Jobs,
    batch_id: str,
    action: Literal["pause", "resume", "cancel", "retry", "discard"],
    payload: SelectedFiles | None = None,
) -> dict:
    return jobs.control(
        workspace, batch_id, action, payload.file_ids if payload else []
    )


@router.post("/ingestion/batches/{batch_id}/files/{file_id}/password")
async def supply_password(
    workspace: Workspace,
    jobs: Jobs,
    batch_id: str,
    file_id: str,
    request: Request,
) -> dict:
    raw = bytearray()
    invalid = "Supply an authorized PDF password of up to 1024 characters."
    async for block in request.stream():
        if len(raw) + len(block) > 8192:
            raise DocumentValidationError(invalid)
        raw.extend(block)
    try:
        password = json.loads(raw).get("password")
    except (ValueError, AttributeError) as exc:
        raise DocumentValidationError(invalid) from exc
    if not isinstance(password, str) or not 0 < len(password) <= 1024:
        raise DocumentValidationError(invalid)
    return await run_document_operation(
        jobs.supply_password, workspace, batch_id, file_id, password
    )


@router.get("/storage/capacity")
def storage_capacity(workspace: Workspace, jobs: Jobs) -> dict:
    return jobs.capacity(workspace)


@router.post("/storage/cleanup")
def cleanup_storage(workspace: Workspace, jobs: Jobs) -> dict[str, int]:
    return jobs.cleanup(workspace)
