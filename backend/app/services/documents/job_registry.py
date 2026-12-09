"""Durable workspace-scoped job records, quota reservations and worker leases."""

from __future__ import annotations

from collections import Counter
from contextlib import contextmanager
from typing import Any
from uuid import uuid4

from app.core.config import CapacityProfile
from app.core.exceptions import AppException, NotFoundError
from app.services.documents.metadata_store import DocumentMetadataStore, LeaseReleased

LEASE_SECONDS = 90
WORK_STATES = (
    "queued",
    "ready_for_analytics",
    "awaiting_embeddings",
    "paused_by_quota",
    "retry_scheduled",
)
ACTIVE_STATES = ("validating", "parsing", "embedding", "indexing")
FINISHED_STATES = ("indexed", "partially_extracted", "failed_permanently", "cancelled")
RETRYABLE_STATES = ("failed_permanently", "retry_scheduled")


class IngestionRegistry:
    def __init__(self, metadata: DocumentMetadataStore) -> None:
        self._metadata = metadata
        with self.connect(write=True) as db:
            db.executescript("""
                CREATE TABLE IF NOT EXISTS ingestion_batches (
                    id TEXT PRIMARY KEY, workspace_id TEXT NOT NULL,
                    created_at REAL NOT NULL, ocr INTEGER NOT NULL DEFAULT 0,
                    ocr_language TEXT NOT NULL DEFAULT 'eng',
                    include_notes INTEGER NOT NULL DEFAULT 1
                );
                CREATE INDEX IF NOT EXISTS ingestion_batch_workspace
                    ON ingestion_batches(workspace_id, created_at DESC);
                CREATE TABLE IF NOT EXISTS ingestion_files (
                    id TEXT PRIMARY KEY,
                    batch_id TEXT NOT NULL REFERENCES ingestion_batches(id),
                    workspace_id TEXT NOT NULL, filename TEXT NOT NULL,
                    media_type TEXT, size_bytes INTEGER NOT NULL, document_id TEXT NOT
                        NULL,
                    source_path TEXT, state TEXT NOT NULL, attempts INTEGER NOT NULL
                        DEFAULT 0,
                    analytics_ready INTEGER NOT NULL DEFAULT 0,
                    error_code TEXT, message TEXT, next_attempt_at REAL NOT NULL DEFAULT
                        0,
                    owner TEXT, lease_until REAL NOT NULL DEFAULT 0,
                    updated_at REAL NOT NULL, chunks_total INTEGER NOT NULL DEFAULT 0,
                    chunks_completed INTEGER NOT NULL DEFAULT 0, pages_completed INTEGER
                        NOT NULL DEFAULT 0,
                    pages_total INTEGER NOT NULL DEFAULT 0, extraction_bytes INTEGER NOT
                        NULL DEFAULT 0,
                    extracted TEXT, checkpoint_key TEXT
                );
                CREATE INDEX IF NOT EXISTS ingestion_file_queue
                    ON ingestion_files(state, next_attempt_at, updated_at);
                CREATE INDEX IF NOT EXISTS ingestion_file_document
                    ON ingestion_files(workspace_id, document_id);
                CREATE INDEX IF NOT EXISTS ingestion_file_batch
                    ON ingestion_files(batch_id);
                CREATE TABLE IF NOT EXISTS ingestion_embedding_steps (
                    file_id TEXT NOT NULL REFERENCES ingestion_files(id),
                    start_position INTEGER NOT NULL, payload TEXT NOT NULL,
                    size_bytes INTEGER NOT NULL, PRIMARY KEY(file_id, start_position)
                );
                CREATE TABLE IF NOT EXISTS ingestion_quota (
                    provider_key TEXT PRIMARY KEY, resume_at REAL NOT NULL
                );
            """)
        with self.connect(write=True) as db:
            columns = {
                row["name"]
                for row in db.execute("PRAGMA table_info(ingestion_batches)")
            }
            if "ocr_language" not in columns:
                db.execute(
                    "ALTER TABLE ingestion_batches ADD COLUMN "
                    "ocr_language TEXT NOT NULL DEFAULT 'eng'"
                )
            if "include_notes" not in columns:
                db.execute(
                    "ALTER TABLE ingestion_batches ADD COLUMN "
                    "include_notes INTEGER NOT NULL DEFAULT 1"
                )

    @contextmanager
    def connect(self, *, write: bool = False):
        with self._metadata.transaction() as db:
            if write:
                db.execute("BEGIN IMMEDIATE")
            yield db

    @staticmethod
    def _totals(db, workspace: str) -> tuple[int, int, int, int, int, int, int]:
        retained = db.execute(
            """SELECT COALESCE(SUM(bytes), 0) FROM (
                   SELECT document_versions.file_path, MAX(document_versions.size_bytes)
                       AS bytes
                   FROM document_versions JOIN documents USING (document_id,
                       workspace_id)
                   WHERE document_versions.workspace_id=? AND
                       documents.status!='deleted'
                   AND document_versions.file_path IS NOT NULL
                   GROUP BY document_versions.file_path
               )""",
            (workspace,),
        ).fetchone()[0]
        documents, chunks = db.execute(
            """SELECT COUNT(*), COALESCE(SUM(chunks_indexed),0) FROM documents
               WHERE workspace_id=? AND status='active'""",
            (workspace,),
        ).fetchone()
        jobs, reserved, prepared, extraction = db.execute(
            """SELECT COUNT(*), COALESCE(SUM(size_bytes),0),
                      COALESCE(SUM(chunks_total),0), COALESCE(SUM(extraction_bytes),0)
               FROM ingestion_files f WHERE workspace_id=? AND source_path IS NOT NULL
               AND NOT EXISTS (SELECT 1 FROM documents d WHERE
                   d.workspace_id=f.workspace_id
                               AND d.document_id=f.document_id AND
                                   d.status='active')""",
            (workspace,),
        ).fetchone()
        checkpoints = db.execute(
            """SELECT COALESCE(SUM(e.size_bytes),0) FROM ingestion_embedding_steps e
               JOIN ingestion_files f ON e.file_id=f.id WHERE workspace_id=?""",
            (workspace,),
        ).fetchone()[0]
        return (
            retained,
            documents,
            chunks,
            jobs,
            reserved,
            prepared,
            extraction + checkpoints,
        )

    def admit(
        self,
        workspace: str,
        files: list[dict],
        ocr: bool,
        limit: CapacityProfile,
        now: float,
        *,
        ocr_language: str,
        include_notes: bool,
    ) -> tuple[str, list[dict]]:
        batch_id = uuid4().hex
        duplicates = []
        with self.connect(write=True) as db:
            retained, documents, _, jobs, reserved, _, _ = self._totals(db, workspace)
            db.execute(
                """INSERT INTO
                    ingestion_batches(id,workspace_id,created_at,ocr,ocr_language,
                   include_notes) VALUES (?,?,?,?,?,?)""",
                (batch_id, workspace, now, int(ocr), ocr_language, int(include_notes)),
            )
            for file in files:
                known = db.execute(
                    """SELECT 1 FROM documents WHERE workspace_id=? AND content_hash=?
                       AND status IN ('active','deleting')
                       UNION ALL SELECT 1 FROM ingestion_files
                       WHERE workspace_id=? AND document_id=? AND source_path IS NOT
                           NULL
                       LIMIT 1""",
                    (workspace, file["document_id"], workspace, file["document_id"]),
                ).fetchone()
                state, error_code, message, path = (
                    "queued",
                    None,
                    None,
                    file["source_path"],
                )
                if known:
                    duplicates.append(file)
                    state, error_code, message, path = (
                        "cancelled",
                        "duplicate_upload",
                        "This source is already retained.",
                        None,
                    )
                else:
                    jobs += 1
                    reserved += file["size_bytes"]
                    if (
                        jobs > limit.max_pending_jobs
                        or documents + jobs > limit.max_documents
                    ):
                        raise AppException(
                            "This workspace has reached its document or queue limit.",
                            code="workspace_document_limit_exceeded",
                            status_code=429,
                        )
                    if retained + reserved > limit.max_workspace_bytes:
                        raise AppException(
                            "This batch exceeds available workspace storage.",
                            code="workspace_storage_limit_exceeded",
                            status_code=429,
                        )
                db.execute(
                    """INSERT INTO
                        ingestion_files(id,batch_id,workspace_id,filename,media_type,
                        size_bytes,document_id,source_path,state,error_code,message,updated_at)
                        VALUES (?,?,?,?,?,?,?,?,?,?,?,?)""",
                    (
                        file["id"],
                        batch_id,
                        workspace,
                        file["filename"],
                        file["media_type"],
                        file["size_bytes"],
                        file["document_id"],
                        path,
                        state,
                        error_code,
                        message,
                        now,
                    ),
                )
        return batch_id, duplicates

    def _batch(self, db, row) -> dict:
        files = [
            dict(file)
            for file in db.execute(
                """SELECT
                    id,document_id,filename,state,error_code,message,analytics_ready,chunks_total,
                      chunks_completed,pages_total,pages_completed,size_bytes,next_attempt_at
               FROM ingestion_files WHERE batch_id=? ORDER BY rowid""",
                (row["id"],),
            )
        ]
        for file in files:
            file["analytics_ready"] = bool(file["analytics_ready"])
        counts = dict(Counter(file["state"] for file in files))
        state = next(iter(counts)) if len(counts) == 1 else "processing"
        if len(counts) > 1 and set(counts).issubset(FINISHED_STATES):
            state = "complete"
        return {
            **dict(row),
            "state": state,
            "files": files,
            "counts": counts,
            "total_files": len(files),
        }

    def get_batch(self, workspace: str, batch_id: str) -> dict:
        with self.connect() as db:
            row = db.execute(
                """SELECT id,created_at FROM ingestion_batches WHERE workspace_id=? AND
                    id=?""",
                (workspace, batch_id),
            ).fetchone()
            if row is None:
                raise NotFoundError("Ingestion batch not found.")
            return self._batch(db, row)

    def list_batches(self, workspace: str, limit: int, offset: int) -> list[dict]:
        with self.connect() as db:
            rows = db.execute(
                """SELECT id,created_at FROM ingestion_batches WHERE workspace_id=?
                   ORDER BY created_at DESC,rowid DESC LIMIT ? OFFSET ?""",
                (workspace, limit, offset),
            ).fetchall()
            return [self._batch(db, row) for row in rows]

    def claim(self, owner: str, now: float, credential_owner: str) -> dict | None:
        with self.connect(write=True) as db:
            db.execute(
                """UPDATE ingestion_files SET owner=NULL, lease_until=0,
                      state=CASE WHEN state IN
                          ('validating','parsing','embedding','indexing')
                                 THEN 'queued' ELSE state END
                   WHERE owner IS NOT NULL AND lease_until<=?""",
                (now,),
            )
            row = db.execute(
                """SELECT f.*, b.ocr,b.ocr_language,b.include_notes
                   FROM ingestion_files f JOIN ingestion_batches b ON b.id=f.batch_id
                   WHERE (f.owner IS NULL OR f.owner=?) AND f.source_path IS NOT NULL
                   AND f.next_attempt_at<=?
                   AND f.state IN ('queued','ready_for_analytics','awaiting_embeddings',
                                  'paused_by_quota','retry_scheduled')
                   ORDER BY f.updated_at,f.rowid LIMIT 1""",
                (credential_owner, now),
            ).fetchone()
            if row is None:
                return None
            db.execute(
                """UPDATE ingestion_files SET owner=?,lease_until=?,state='validating'
                   WHERE id=?""",
                (owner, now + LEASE_SECONDS, row["id"]),
            )
            return dict(row)

    def owned(self, file_id: str, owner: str) -> bool:
        with self.connect() as db:
            row = db.execute(
                "SELECT state FROM ingestion_files WHERE id=? AND owner=?",
                (file_id, owner),
            ).fetchone()
            return bool(row and row["state"] not in ("paused_by_user", "cancelled"))

    def heartbeat(self, file_id: str, owner: str, now: float) -> None:
        with self.connect(write=True) as db:
            db.execute(
                "UPDATE ingestion_files SET lease_until=? WHERE id=? AND owner=?",
                (now + LEASE_SECONDS, file_id, owner),
            )

    def update(self, file_id: str, owner: str, now: float, **fields: Any) -> None:
        with self.connect(write=True) as db:
            self._update(db, file_id, owner, now, **fields)

    @staticmethod
    def _update(db, file_id: str, owner: str, now: float, **fields: Any) -> None:
        fields["updated_at"] = now
        parameters = ", ".join(f"{field}=?" for field in fields)
        result = db.execute(
            f"""UPDATE ingestion_files SET {parameters} WHERE id=? AND owner=?
                AND state NOT IN ('paused_by_user','cancelled')""",
            (*fields.values(), file_id, owner),
        )
        if not result.rowcount:
            raise LeaseReleased

    def release(self, file_id: str, owner: str) -> None:
        with self.connect(write=True) as db:
            db.execute(
                "UPDATE ingestion_files SET owner=NULL, lease_until=0 "
                "WHERE id=? AND owner=?",
                (file_id, owner),
            )

    def quota_until(self, provider: str) -> float:
        with self.connect() as db:
            row = db.execute(
                "SELECT resume_at FROM ingestion_quota WHERE provider_key=?",
                (provider,),
            ).fetchone()
            return row["resume_at"] if row else 0.0

    def pause_quota(self, provider: str, resume_at: float) -> None:
        with self.connect(write=True) as db:
            db.execute(
                """INSERT INTO ingestion_quota(provider_key,resume_at) VALUES (?,?)
                   ON CONFLICT(provider_key) DO UPDATE SET
                       resume_at=MAX(resume_at,excluded.resume_at)""",
                (provider, resume_at),
            )

    def reserve_chunks(
        self, job: dict, owner: str, total: int, now: float, capacity: CapacityProfile
    ) -> None:
        with self.connect(write=True) as db:
            _, _, indexed, _, _, prepared, _ = self._totals(db, job["workspace_id"])
            previous = db.execute(
                "SELECT chunks_total FROM ingestion_files WHERE id=?", (job["id"],)
            ).fetchone()[0]
            if indexed + prepared - previous + total > capacity.max_chunks:
                raise AppException(
                    "This workspace has reached its indexed chunk limit.",
                    status_code=409,
                    code="workspace_chunk_limit_exceeded",
                )
            self._update(
                db, job["id"], owner, now, chunks_total=total, state="embedding"
            )

    def store_extraction(
        self,
        job: dict,
        owner: str,
        extracted: str,
        size: int,
        analytics_ready: bool,
        media_type: str,
        now: float,
        capacity: CapacityProfile,
    ) -> None:
        with self.connect(write=True) as db:
            retained = db.execute(
                "SELECT COALESCE(SUM(extraction_bytes),0) "
                "FROM ingestion_files WHERE workspace_id=?",
                (job["workspace_id"],),
            ).fetchone()[0]
            if retained + size > capacity.max_temporary_bytes:
                raise AppException(
                    "Temporary extraction capacity has been reached.",
                    status_code=409,
                    code="extraction_capacity_exceeded",
                )
            self._update(
                db,
                job["id"],
                owner,
                now,
                extracted=extracted,
                extraction_bytes=size,
                analytics_ready=int(analytics_ready),
                media_type=media_type,
                state="ready_for_analytics"
                if analytics_ready
                else "awaiting_embeddings",
            )

    def prepare_checkpoints(
        self, job: dict, owner: str, key: str, now: float
    ) -> dict[int, str]:
        with self.connect(write=True) as db:
            if job["checkpoint_key"] != key:
                db.execute(
                    "DELETE FROM ingestion_embedding_steps WHERE file_id=?",
                    (job["id"],),
                )
                self._update(
                    db, job["id"], owner, now, checkpoint_key=key, chunks_completed=0
                )
            return dict(
                db.execute(
                    "SELECT start_position,payload "
                    "FROM ingestion_embedding_steps WHERE file_id=?",
                    (job["id"],),
                ).fetchall()
            )

    def save_checkpoint(
        self,
        job: dict,
        owner: str,
        start: int,
        completed: int,
        payload: str,
        now: float,
        capacity: CapacityProfile,
    ) -> None:
        size = len(payload.encode("utf-8"))
        with self.connect(write=True) as db:
            retained = db.execute(
                """SELECT COALESCE(SUM(e.size_bytes),0) FROM ingestion_embedding_steps e
                   JOIN ingestion_files f ON e.file_id=f.id WHERE workspace_id=?""",
                (job["workspace_id"],),
            ).fetchone()[0]
            if retained + size > capacity.max_checkpoint_bytes:
                raise AppException(
                    "Embedding checkpoints exceed processing storage capacity.",
                    status_code=409,
                    code="checkpoint_capacity_exceeded",
                )
            db.execute(
                "INSERT INTO ingestion_embedding_steps VALUES (?,?,?,?)",
                (job["id"], start, payload, size),
            )
            self._update(db, job["id"], owner, now, chunks_completed=completed)

    def complete(
        self, job: dict, owner: str, count: int, partial: bool, now: float
    ) -> None:
        with self.connect(write=True) as db:
            self._update(
                db,
                job["id"],
                owner,
                now,
                source_path=None,
                extracted=None,
                extraction_bytes=0,
                state="partially_extracted" if partial else "indexed",
                chunks_total=count,
                chunks_completed=count,
                error_code=None,
                message=None,
                next_attempt_at=0,
            )
            db.execute(
                "DELETE FROM ingestion_embedding_steps WHERE file_id=?", (job["id"],)
            )

    def discard_cancelled(
        self, workspace: str, delete_source, document_id: str | None = None
    ) -> None:
        with self.connect(write=True) as db:
            rows = db.execute(
                """SELECT * FROM ingestion_files WHERE workspace_id=? AND
                    state='cancelled' AND (? IS NULL OR document_id=?)
                   AND source_path IS NOT NULL AND owner IS NULL""",
                (workspace, document_id, document_id),
            ).fetchall()
            for row in rows:
                active = db.execute(
                    "SELECT 1 FROM documents "
                    "WHERE workspace_id=? AND file_path=? AND status='active'",
                    (workspace, row["source_path"]),
                ).fetchone()
                if not active and not delete_source(row):
                    continue
                db.execute(
                    "DELETE FROM ingestion_embedding_steps WHERE file_id=?",
                    (row["id"],),
                )

                db.execute(
                    """UPDATE ingestion_files SET source_path=NULL,extracted=NULL,
                               extraction_bytes=0,chunks_total=0,chunks_completed=0
                                   WHERE id=?""",
                    (row["id"],),
                )

    def has_retained_sources(self, workspace: str, document_id: str) -> bool:
        with self.connect() as db:
            return bool(
                db.execute(
                    "SELECT 1 FROM ingestion_files "
                    "WHERE workspace_id=? AND document_id=? "
                    "AND source_path IS NOT NULL LIMIT 1",
                    (workspace, document_id),
                ).fetchone()
            )

    def change_state(
        self, workspace: str, batch_id: str, action: str, ids: list[str], now: float
    ) -> None:
        self.get_batch(workspace, batch_id)
        with self.connect(write=True) as db:
            files = db.execute(
                "SELECT * FROM ingestion_files WHERE batch_id=? AND workspace_id=?",
                (batch_id, workspace),
            ).fetchall()
            known_ids = {row["id"] for row in files}
            if set(ids) - known_ids:
                raise NotFoundError("Ingestion file not found in this batch.")
            for file in files:
                if ids and file["id"] not in ids:
                    continue
                target = None
                state = file["state"]
                if action == "pause" and state in (*WORK_STATES, *ACTIVE_STATES[:-1]):
                    target = "paused_by_user"
                elif (
                    action == "resume"
                    and state == "paused_by_user"
                    or action == "retry"
                    and state in RETRYABLE_STATES
                ):
                    target = "queued"
                elif (
                    action == "cancel"
                    and state not in (*FINISHED_STATES, "indexing")
                    or action == "discard"
                    and state
                    in (
                        "cancelled",
                        "failed_permanently",
                        "awaiting_authorized_password",
                    )
                ):
                    target = "cancelled"
                if target and file["source_path"]:
                    db.execute(
                        """UPDATE ingestion_files SET
                            state=?,next_attempt_at=0,error_code=NULL,
                           attempts=CASE WHEN ?='retry' THEN 0 ELSE attempts END,
                           analytics_ready=CASE WHEN ?='cancelled' THEN 0 ELSE
                               analytics_ready END,
                           message=NULL,updated_at=? WHERE id=?""",
                        (target, action, target, now, file["id"]),
                    )

    def credential_ready(
        self, workspace: str, batch_id: str, file_id: str, owner: str, now: float
    ) -> bool:
        with self.connect(write=True) as db:
            return bool(
                db.execute(
                    """UPDATE ingestion_files SET
                        state='queued',next_attempt_at=0,updated_at=?,
                       owner=?,lease_until=? WHERE workspace_id=? AND batch_id=? AND
                           id=?
                       AND state='awaiting_authorized_password'""",
                    (now, owner, now + LEASE_SECONDS, workspace, batch_id, file_id),
                ).rowcount
            )

    def get_dataset(self, workspace: str, document_id: str) -> dict | None:
        with self.connect() as db:
            row = db.execute(
                """SELECT filename, media_type, document_id, source_path AS file_path
                   FROM ingestion_files f WHERE workspace_id=? AND document_id=?
                   AND analytics_ready=1 AND source_path IS NOT NULL
                   AND NOT EXISTS (SELECT 1 FROM documents d WHERE
                       d.workspace_id=f.workspace_id
                                   AND d.document_id=f.document_id AND
                                       d.status!='active')
                   ORDER BY updated_at DESC LIMIT 1""",
                (workspace, document_id),
            ).fetchone()
            return dict(row) if row else None

    def datasets(self, workspace: str, limit: int, offset: int) -> list[dict]:
        with self.connect() as db:
            return [
                dict(row)
                for row in db.execute(
                    """WITH available AS (
                       SELECT document_id,filename,media_type,1 AS
                           semantic_ready,updated_at
                       FROM documents WHERE workspace_id=? AND status='active'
                       AND file_path IS NOT NULL AND
                           (lower(filename) LIKE '%.csv' OR lower(filename) LIKE '%.tsv'
                            OR lower(filename) LIKE '%.xlsx')
                       UNION ALL
                       SELECT f.document_id, f.filename, f.media_type, 0,
                              strftime('%Y-%m-%dT%H:%M:%f', f.updated_at, 'unixepoch')
                       FROM ingestion_files f WHERE f.workspace_id=? AND
                           f.analytics_ready=1
                       AND f.source_path IS NOT NULL AND NOT EXISTS (
                           SELECT 1 FROM documents d WHERE d.workspace_id=f.workspace_id
                           AND d.document_id=f.document_id)
                   )
                   SELECT document_id,filename,media_type,semantic_ready,1 AS
                       analytics_ready
                   FROM available ORDER BY updated_at DESC,document_id LIMIT ? OFFSET
                       ?""",
                    (workspace, workspace, limit, offset),
                )
            ]

    def capacity(self, workspace: str, cap: CapacityProfile) -> dict:
        with self.connect() as db:
            retained, documents, chunks, jobs, reserved, prepared, processing = (
                self._totals(db, workspace)
            )
            cleanup = db.execute(
                """SELECT COUNT(*),COALESCE(SUM(size_bytes),0) FROM ingestion_files
                   WHERE workspace_id=? AND state IN ('failed_permanently','cancelled')
                   AND source_path IS NOT NULL""",
                (workspace,),
            ).fetchone()
            stale_indexes = db.execute(
                "SELECT COUNT(*) FROM staged_document_indexes WHERE workspace_id=?",
                (workspace,),
            ).fetchone()[0]
            historical = db.execute(
                """SELECT COUNT(*) FROM document_versions v JOIN documents d
                   USING(workspace_id,document_id) WHERE v.workspace_id=?
                   AND d.status='active' AND v.status='superseded'""",
                (workspace,),
            ).fetchone()[0]
        return {
            "profile": cap.name,
            "usage": {
                "source_bytes": retained,
                "documents": documents,
                "chunks": chunks,
                "processing_bytes": processing,
            },
            "limits": {
                "upload_bytes": cap.max_upload_bytes,
                "source_bytes": cap.max_workspace_bytes,
                "documents": cap.max_documents,
                "chunks": cap.max_chunks,
                "extracted_bytes": cap.max_extracted_bytes,
                "temporary_bytes": cap.max_temporary_bytes,
                "checkpoint_bytes": cap.max_checkpoint_bytes,
                "jobs": cap.max_pending_jobs,
                "batch_files": cap.max_batch_files,
            },
            "reserved": {
                "source_bytes": reserved,
                "documents": jobs,
                "jobs": jobs,
                "chunks": prepared,
            },
            "cleanup": {
                "files": cleanup[0],
                "source_bytes": cleanup[1],
                "staged_indexes": stale_indexes,
                "historical_versions": historical,
            },
        }

    def tracked_sources(self, workspace: str) -> set[str]:
        with self.connect() as db:
            return {
                row[0]
                for row in db.execute(
                    """SELECT file_path FROM document_versions WHERE workspace_id=?
                   UNION SELECT file_path FROM documents WHERE workspace_id=?
                   UNION SELECT source_path FROM ingestion_files WHERE workspace_id=?
                   UNION SELECT file_path FROM staged_document_indexes WHERE
                       workspace_id=?""",
                    (workspace,) * 4,
                )
                if row[0]
            }
