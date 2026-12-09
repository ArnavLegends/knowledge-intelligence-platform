"""FastAPI application entry point for the Knowledge Intelligence Platform."""

from contextlib import asynccontextmanager
from pathlib import Path
from threading import BoundedSemaphore

from fastapi import FastAPI, Request
from fastapi.responses import JSONResponse
from fastapi.staticfiles import StaticFiles

from app.api.v1.router import api_v1_router
from app.core.config import get_capacity_profile, settings
from app.core.exceptions import error_payload, register_exception_handlers
from app.core.logging import setup_logging
from app.core.workspace_registry import get_workspace_registry
from app.middleware.request_logging import RequestLoggingMiddleware
from app.services.documents.jobs import get_ingestion_jobs


@asynccontextmanager
async def lifespan(app: FastAPI):
    """Initialize application services on startup and clean up on shutdown."""
    setup_logging()
    get_workspace_registry()
    jobs = get_ingestion_jobs()
    jobs.start()
    try:
        yield
    finally:
        from app.core.async_executor import shutdown_executor

        jobs.stop()
        shutdown_executor(wait=False)


app = FastAPI(
    title=settings.app_name,
    description=(
        "Workspace-scoped document retrieval and Retrieval-Augmented Generation (RAG) "
        "platform with multi-tenant isolation, semantic vector search, "
        "source-grounded question answering, and structured citation provenance."
    ),
    version=settings.app_version,
    lifespan=lifespan,
)

app.add_middleware(RequestLoggingMiddleware)
register_exception_handlers(app)
app.include_router(api_v1_router, prefix="/api/v1")
_upload_slots = BoundedSemaphore(4)


@app.middleware("http")
async def bound_uploads(request: Request, call_next):
    path = request.url.path.rstrip("/")
    is_batch = path == "/api/v1/ingestion/batches"
    is_upload = request.method == "POST" and (
        is_batch
        or path == "/api/v1/documents"
        or (path.startswith("/api/v1/documents/") and path.endswith("/replace"))
    )
    if not is_upload:
        return await call_next(request)
    try:
        length = int(request.headers.get("content-length", ""))
    except ValueError:
        return JSONResponse(
            status_code=411,
            content=error_payload(
                "upload_length_required",
                "Send the upload with a Content-Length header.",
            ),
        )
    capacity = get_capacity_profile()
    upload_limit = (
        capacity.max_temporary_bytes if is_batch else capacity.max_upload_bytes
    )
    if length < 0 or length > upload_limit + 64 * 1024:
        return JSONResponse(
            status_code=413,
            content=error_payload(
                "upload_too_large", "The file exceeds the workspace upload limit."
            ),
        )
    if not _upload_slots.acquire(blocking=False):
        return JSONResponse(
            status_code=429,
            content=error_payload(
                "uploads_busy", "Other uploads are processing. Retry shortly."
            ),
            headers={"Retry-After": "2"},
        )
    try:
        return await call_next(request)
    finally:
        _upload_slots.release()


@app.get("/health")
def health_check() -> dict[str, str]:
    """Return a simple health status for operational monitoring."""
    return {"status": "healthy"}


@app.get("/ready")
def readiness_check() -> dict[str, str]:
    """Return application-level readiness to serve requests."""
    report = {"status": "ready"}
    if settings.deployment_profile != "cloud" and settings.dev_startup_id:
        report["startup_id"] = settings.dev_startup_id
    return report


_frontend = Path(__file__).resolve().parents[2] / "frontend-web" / "dist"
if (_frontend / "index.html").is_file():
    app.mount("/", StaticFiles(directory=_frontend, html=True), name="react-frontend")
