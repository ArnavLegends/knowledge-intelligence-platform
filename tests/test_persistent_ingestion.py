"""Persistent ingestion stays available across quota pauses and worker replacement."""

from io import BytesIO

import pytest

from app.core.config import Settings, get_capacity_profile
from app.core.exceptions import EmbeddingRateLimitError
from app.services.analytics.models import AnalyticsRequest
from app.services.analytics.service import run_retained_analytics
from app.services.chunking.models import Chunk
from app.services.documents.job_registry import IngestionRegistry, LeaseReleased
from app.services.documents.jobs import BatchUpload, IngestionJobs
from app.services.documents.metadata_store import DocumentMetadataStore
from app.services.documents.service import DocumentIngestionService
from app.services.documents.storage import LocalDocumentStorage
from app.services.embeddings.models import Embedding
from app.services.indexing.models import IndexingResult


def test_document_deletion_cancels_matching_lease_and_blocks_stale_publication(
    tmp_path,
):
    settings = Settings(
        workspace_db_path=str(tmp_path / "state.db"),
        document_storage_dir=str(tmp_path / "source"),
    )
    metadata = DocumentMetadataStore(settings.workspace_db_path)
    storage = LocalDocumentStorage(settings.document_storage_dir)
    jobs = IngestionJobs(settings, metadata, storage)
    registry = IngestionRegistry(metadata)
    content = b"Release scope fixture"
    batches = [
        jobs.submit(
            workspace, [BatchUpload("policy.txt", "text/plain", BytesIO(content))]
        )
        for workspace in ("workspace_a", "workspace_b")
    ]
    workspace = "workspace_a"
    job = batches[0]["files"][0]
    record = dict(
        document_id=job["document_id"],
        workspace_id=workspace,
        filename="policy.txt",
        content_hash=job["document_id"],
        media_type="text/plain",
        size_bytes=len(content),
    )
    lease = registry.claim("worker_lease", 1e10, "worker_process")
    assert lease["id"] == job["id"]
    registry.update(job["id"], "worker_lease", 1e10, state="indexing")
    metadata.record_document(**record)
    metadata.begin_deletion(job["document_id"], workspace)
    assert (
        jobs.get_batch(workspace, batches[0]["id"])["files"][0]["state"] == "cancelled"
    )
    assert (
        jobs.get_batch("workspace_b", batches[1]["id"])["files"][0]["state"] == "queued"
    )
    with pytest.raises(LeaseReleased):
        metadata.record_document(**record, publish_lease=(job["id"], "worker_lease"))


def test_ready_dataset_survives_quota_pause_and_restart(tmp_path):
    config = Settings(
        workspace_db_path=str(tmp_path / "jobs.db"),
        document_storage_dir=str(tmp_path / "sources"),
    )
    metadata = DocumentMetadataStore(config.workspace_db_path)
    storage = LocalDocumentStorage(config.document_storage_dir)
    calls = []

    class Indexer:
        def index_retained_document(self, document, workspace_id, **options):
            calls.append((document.id, workspace_id))
            if len(calls) == 1:
                raise EmbeddingRateLimitError()
            return IndexingResult(document_id=document.id, chunks_indexed=1)

    now = [100.0]
    args = (config, metadata, storage)
    options = dict(
        clock=lambda: now[0],
        indexer_factory=Indexer,
        ingestion_factory=DocumentIngestionService,
    )
    jobs = IngestionJobs(*args, **options)
    batch = jobs.submit(
        "alpha",
        [
            BatchUpload(
                "revenue.csv",
                "text/csv",
                BytesIO(b"Quarter,Revenue\nQ1,12\nQ2,15\nQ3,18\nQ4,21\n"),
            )
        ],
    )
    assert jobs.process_next()
    file = jobs.get_batch("alpha", batch["id"])["files"][0]
    assert file["state"] == "paused_by_quota"
    assert file["analytics_ready"]
    assert not jobs.process_next()
    assert not jobs.get_dataset("beta", file["document_id"])
    recovered = IngestionJobs(*args, **options)
    assert (
        recovered.get_dataset("alpha", file["document_id"])["filename"] == "revenue.csv"
    )
    calc = run_retained_analytics(
        AnalyticsRequest(
            document_id=file["document_id"],
            operation="period_comparison",
            group_col="Quarter",
            value_col="Revenue",
        ),
        "alpha",
        metadata,
        storage,
        recovered,
    )
    assert calc.values["growth_percent"] == 75.0
    assert calc.values["highest_period"] == "Q4"
    assert [row["change_percent"] for row in calc.table_rows] == [
        None,
        25.0,
        20.0,
        16.67,
    ]
    summary = run_retained_analytics(
        AnalyticsRequest(document_id=file["document_id"], operation="describe"),
        "alpha",
        metadata,
        storage,
        recovered,
    ).values["numeric_summary"]["Revenue"]
    assert [summary[key] for key in ("sum", "mean", "median", "min", "max")] == [
        66,
        16.5,
        16.5,
        12,
        21,
    ]
    assert not recovered.process_next()
    now[0] += 600
    assert recovered.process_next()
    assert recovered.get_batch("alpha", batch["id"])["files"][0]["state"] == "indexed"
    assert len(calls) == 2


def test_resumed_worker_skips_completed_embedding_batches(tmp_path):
    config = Settings(
        workspace_db_path=str(tmp_path / "jobs.db"),
        document_storage_dir=str(tmp_path / "sources"),
    )
    args = (
        config,
        DocumentMetadataStore(config.workspace_db_path),
        LocalDocumentStorage(config.document_storage_dir),
    )
    calls = []
    clock = [100.0]

    def embed(chunks):
        calls.append(chunks[0].index)
        if len(calls) == 2:
            raise EmbeddingRateLimitError(retry_after_seconds=5)
        return [
            Embedding(source_id=item.id, vector=[1.0], dimensions=1) for item in chunks
        ]

    class Indexer:
        def index_retained_document(self, document, workspace_id, **options):
            assert workspace_id == "checkpoint"
            chunks = [
                Chunk(
                    id=str(i),
                    document_id=document.id,
                    index=i,
                    text="content",
                    character_count=7,
                )
                for i in range(30)
            ]
            result = options["embed"](chunks, embed)
            options["on_publish"]()
            return IndexingResult(document_id=document.id, chunks_indexed=len(result))

    options = dict(clock=lambda: clock[0], indexer_factory=Indexer)
    jobs = IngestionJobs(*args, **options)
    batch = jobs.submit(
        "checkpoint", [BatchUpload("sample.txt", "text/plain", BytesIO(b"content"))]
    )
    assert jobs.process_next()
    job = jobs.get_batch("checkpoint", batch["id"])["files"][0]
    assert (job["chunks_completed"], job["chunks_total"]) == (16, 30)
    assert job["next_attempt_at"] == 105.0
    recovered = IngestionJobs(*args, **options)
    assert not recovered.process_next()
    clock[0] = 105.0
    assert recovered.process_next()
    assert calls == [0, 16, 16]


def test_extended_capacity_requires_explicit_profile():
    assert get_capacity_profile(Settings()).max_documents == 50
    assert (
        get_capacity_profile(Settings(deployment_profile="local")).max_documents == 200
    )
    extended = get_capacity_profile(Settings(deployment_profile="extended_local"))
    assert extended.max_documents == 2_000
    assert extended.max_upload_bytes == 250 * 1024 * 1024
