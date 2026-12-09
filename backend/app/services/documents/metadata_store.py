"""SQLite document metadata and versioned lifecycle store."""

import logging
import os
import sqlite3
import threading
import uuid
from contextlib import contextmanager
from datetime import UTC, datetime
from time import time
from typing import Any

from app.core.config import settings as default_settings
from app.core.exceptions import AppException
from app.services.intelligence.history_sources import scrub_deleted_source

logger = logging.getLogger(__name__)


class LeaseReleased(Exception):
    """The ingestion worker lost permission to publish its attempt."""


class DocumentMetadataStore:
    """Thread-safe persistent store.

    Manages document metadata, versions, and lifecycle.
    """

    def __init__(self, db_path: str | None = None) -> None:
        self._db_path = db_path or default_settings.workspace_db_path
        self._lock = threading.Lock()
        self._ensure_storage()

    @contextmanager
    def _get_connection(self):
        conn = sqlite3.connect(self._db_path, check_same_thread=False)
        conn.row_factory = sqlite3.Row
        conn.execute("PRAGMA journal_mode = WAL")
        conn.execute("PRAGMA foreign_keys = ON")
        try:
            with conn:
                yield conn
        finally:
            conn.close()

    def transaction(self):
        """Open a transaction shared with document lifecycle tables."""
        return self._get_connection()

    @property
    def database_path(self) -> str:
        return self._db_path

    def _ensure_storage(self) -> None:
        os.makedirs(os.path.dirname(os.path.abspath(self._db_path)), exist_ok=True)
        with self._lock, self._get_connection() as conn:
            conn.execute(
                """
                CREATE TABLE IF NOT EXISTS documents (
                    document_id TEXT NOT NULL,
                    workspace_id TEXT NOT NULL,
                    filename TEXT NOT NULL,
                    content_hash TEXT NOT NULL,
                    media_type TEXT NOT NULL,
                    size_bytes INTEGER NOT NULL,
                    active_version INTEGER NOT NULL DEFAULT 1,
                    status TEXT NOT NULL DEFAULT 'active',
                    file_path TEXT,
                    chunks_indexed INTEGER NOT NULL DEFAULT 0,
                    created_at TEXT NOT NULL,
                    updated_at TEXT NOT NULL,
                    PRIMARY KEY (document_id, workspace_id)
                )
                """
            )
            conn.execute(
                """
                CREATE INDEX IF NOT EXISTS idx_documents_ws_status
                ON documents (workspace_id, status)
                """
            )
            columns = {
                info["name"] for info in conn.execute("PRAGMA table_info(documents)")
            }
            if "index_generation" not in columns:
                conn.execute("ALTER TABLE documents ADD COLUMN index_generation TEXT")
            if "indexed_at" not in columns:
                conn.execute("ALTER TABLE documents ADD COLUMN indexed_at TEXT")
            conn.execute(
                """
                CREATE TABLE IF NOT EXISTS document_versions (
                    version_id TEXT PRIMARY KEY,
                    document_id TEXT NOT NULL,
                    workspace_id TEXT NOT NULL,
                    version_number INTEGER NOT NULL,
                    content_hash TEXT NOT NULL,
                    filename TEXT NOT NULL,
                    file_path TEXT,
                    media_type TEXT NOT NULL,
                    size_bytes INTEGER NOT NULL,
                    chunks_indexed INTEGER NOT NULL DEFAULT 0,
                    status TEXT NOT NULL DEFAULT 'active',
                    created_at TEXT NOT NULL,
                    FOREIGN KEY (document_id, workspace_id)
                        REFERENCES documents (document_id, workspace_id)
                        ON DELETE CASCADE
                )
                """
            )
            conn.execute(
                """
                CREATE INDEX IF NOT EXISTS idx_versions_doc
                ON document_versions (document_id, workspace_id, version_number)
                """
            )
            conn.execute(
                """CREATE TABLE IF NOT EXISTS staged_document_indexes (
                       workspace_id TEXT NOT NULL, document_id TEXT NOT NULL,
                       generation TEXT NOT NULL, filename TEXT, file_path TEXT,
                       created_at REAL NOT NULL, PRIMARY KEY(workspace_id, generation)
                   )"""
            )

    def track_index_stage(
        self, workspace_id, document_id, generation, filename, file_path
    ):
        with self._lock, self._get_connection() as conn:
            conn.execute(
                "INSERT OR IGNORE INTO staged_document_indexes VALUES (?,?,?,?,?,?)",
                (workspace_id, document_id, generation, filename, file_path, time()),
            )

    def stale_index_stages(self, workspace_id: str, before: float) -> list[dict]:
        with self._get_connection() as conn:
            rows = conn.execute(
                """SELECT * FROM staged_document_indexes WHERE workspace_id=?
                   AND created_at<? ORDER BY created_at LIMIT 100""",
                (workspace_id, before),
            )
            return [dict(row) for row in rows]

    @staticmethod
    def _clear_index_stage(conn, workspace_id: str, generation: str) -> None:
        conn.execute(
            "DELETE FROM staged_document_indexes WHERE workspace_id=? AND generation=?",
            (workspace_id, generation),
        )

    def finish_index_stage(self, workspace_id: str, generation: str) -> None:
        with self._lock, self._get_connection() as conn:
            self._clear_index_stage(conn, workspace_id, generation)

    @staticmethod
    def _check_publication(conn, workspace_id, document_id, row, expected_state, lease):
        if (
            lease
            and not conn.execute(
                "SELECT 1 FROM ingestion_files WHERE workspace_id=? AND document_id=? "
                "AND id=? AND owner=? AND state='indexing'",
                (workspace_id, document_id, *lease),
            ).fetchone()
        ):
            raise LeaseReleased()
        current = (row["status"], row["updated_at"]) if row else ()
        if (row and row["status"] == "deleting") or (
            expected_state is not None and current != expected_state
        ):
            raise AppException(
                "The document changed during indexing. Retry from its current state.",
                code="document_state_changed",
                status_code=409,
            )

    def record_document(
        self,
        document_id: str,
        workspace_id: str,
        filename: str,
        content_hash: str,
        media_type: str,
        size_bytes: int,
        chunks_indexed: int = 0,
        file_path: str | None = None,
        status: str = "active",
        index_generation: str | None = None,
        *,
        expected_state: tuple | None = None,
        publish_lease: tuple[str, str] | None = None,
    ) -> dict[str, Any]:
        """Record or update an active document and initialize version 1."""
        now_iso = datetime.now(UTC).isoformat()
        with self._lock, self._get_connection() as conn:
            conn.execute("BEGIN IMMEDIATE")
            cursor = conn.execute(
                """
                SELECT document_id, active_version, status, updated_at FROM documents
                WHERE document_id = ? AND workspace_id = ?
                """,
                (document_id, workspace_id),
            )
            existing = cursor.fetchone()
            self._check_publication(
                conn, workspace_id, document_id, existing, expected_state, publish_lease
            )

            if existing:
                conn.execute(
                    """
                    UPDATE documents
                    SET filename = ?, content_hash = ?, media_type = ?,
                        size_bytes = ?, chunks_indexed = ?, file_path = ?,
                        status = ?, updated_at = ?, index_generation = ?, indexed_at = ?
                    WHERE document_id = ? AND workspace_id = ?
                    """,
                    (
                        filename,
                        content_hash,
                        media_type,
                        size_bytes,
                        chunks_indexed,
                        file_path,
                        status,
                        now_iso,
                        index_generation,
                        now_iso if chunks_indexed else None,
                        document_id,
                        workspace_id,
                    ),
                )
                conn.execute(
                    """UPDATE document_versions SET
                        filename=?,content_hash=?,media_type=?,
                       size_bytes=?,chunks_indexed=?,file_path=?,status='active'
                       WHERE workspace_id=? AND document_id=? AND version_number=?""",
                    (
                        filename,
                        content_hash,
                        media_type,
                        size_bytes,
                        chunks_indexed,
                        file_path,
                        workspace_id,
                        document_id,
                        existing["active_version"],
                    ),
                )
            else:
                conn.execute(
                    """
                    INSERT INTO documents (
                        document_id, workspace_id, filename, content_hash,
                        media_type, size_bytes, active_version, status,
                        file_path, chunks_indexed, created_at, updated_at,
                       index_generation, indexed_at
                    ) VALUES (?, ?, ?, ?, ?, ?, 1, ?, ?, ?, ?, ?, ?, ?)
                    """,
                    (
                        document_id,
                        workspace_id,
                        filename,
                        content_hash,
                        media_type,
                        size_bytes,
                        status,
                        file_path,
                        chunks_indexed,
                        now_iso,
                        now_iso,
                        index_generation,
                        now_iso if chunks_indexed else None,
                    ),
                )
                # Insert initial version 1
                version_id = f"ver_{uuid.uuid4().hex}"
                conn.execute(
                    """
                    INSERT INTO document_versions (
                        version_id, document_id, workspace_id, version_number,
                        content_hash, filename, file_path, media_type,
                        size_bytes, chunks_indexed, status, created_at
                    ) VALUES (?, ?, ?, 1, ?, ?, ?, ?, ?, ?, 'active', ?)
                    """,
                    (
                        version_id,
                        document_id,
                        workspace_id,
                        content_hash,
                        filename,
                        file_path,
                        media_type,
                        size_bytes,
                        chunks_indexed,
                        now_iso,
                    ),
                )

            if index_generation:
                self._clear_index_stage(conn, workspace_id, index_generation)
        return self.get_document(document_id, workspace_id)  # type: ignore

    def create_replacement_version(
        self,
        document_id: str,
        workspace_id: str,
        filename: str,
        content_hash: str,
        media_type: str,
        size_bytes: int,
        chunks_indexed: int,
        file_path: str | None = None,
        index_generation: str | None = None,
        *,
        expected_state: tuple | None = None,
        publish_lease: tuple[str, str] | None = None,
    ) -> int:
        """Create new version for document, marking previous versions superseded."""
        now_iso = datetime.now(UTC).isoformat()
        with self._lock, self._get_connection() as conn:
            conn.execute("BEGIN IMMEDIATE")
            cursor = conn.execute(
                """
                SELECT active_version, status, updated_at FROM documents
                WHERE document_id = ? AND workspace_id = ?
                """,
                (document_id, workspace_id),
            )
            row = cursor.fetchone()
            self._check_publication(
                conn, workspace_id, document_id, row, expected_state, publish_lease
            )
            if not row:
                raise ValueError(
                    f"Document '{document_id}' not found in workspace '{workspace_id}'."
                )

            new_version = row["active_version"] + 1

            # Mark old versions as superseded
            conn.execute(
                """
                UPDATE document_versions
                SET status = 'superseded'
                WHERE document_id = ? AND workspace_id = ? AND status = 'active'
                """,
                (document_id, workspace_id),
            )

            # Insert new active version
            version_id = f"ver_{uuid.uuid4().hex}"
            conn.execute(
                """
                INSERT INTO document_versions (
                    version_id, document_id, workspace_id, version_number,
                    content_hash, filename, file_path, media_type,
                    size_bytes, chunks_indexed, status, created_at
                ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, 'active', ?)
                """,
                (
                    version_id,
                    document_id,
                    workspace_id,
                    new_version,
                    content_hash,
                    filename,
                    file_path,
                    media_type,
                    size_bytes,
                    chunks_indexed,
                    now_iso,
                ),
            )

            # Update document master record
            conn.execute(
                """
                UPDATE documents
                SET filename = ?, content_hash = ?, media_type = ?,
                    size_bytes = ?, active_version = ?, status = 'active',
                    file_path = ?, chunks_indexed = ?, updated_at = ?,
                    index_generation = ?, indexed_at = ?
                WHERE document_id = ? AND workspace_id = ?
                """,
                (
                    filename,
                    content_hash,
                    media_type,
                    size_bytes,
                    new_version,
                    file_path,
                    chunks_indexed,
                    now_iso,
                    index_generation,
                    now_iso if chunks_indexed else None,
                    document_id,
                    workspace_id,
                ),
            )

            if index_generation:
                self._clear_index_stage(conn, workspace_id, index_generation)
            return new_version

    def get_document(
        self, document_id: str, workspace_id: str
    ) -> dict[str, Any] | None:
        """Retrieve single document record."""
        with self._lock, self._get_connection() as conn:
            cursor = conn.execute(
                """
                SELECT document_id, workspace_id, filename, content_hash,
                       media_type, size_bytes, active_version, status,
                       file_path, chunks_indexed, created_at, updated_at,
                       index_generation, indexed_at
                FROM documents
                WHERE document_id = ? AND workspace_id = ?
                """,
                (document_id, workspace_id),
            )
            row = cursor.fetchone()
            return dict(row) if row else None

    def list_documents(
        self,
        workspace_id: str,
        status: str | None = "active",
        limit: int | None = None,
        offset: int = 0,
        search: str = "",
        file_type: str = "",
    ) -> list[dict[str, Any]]:
        """List documents in workspace filtered by status (default 'active')."""
        with self._lock, self._get_connection() as conn:
            status_clause = "AND status = ?" if status else ""
            filters = (workspace_id, status) if status else (workspace_id,)
            cursor = conn.execute(
                f"""SELECT * FROM documents WHERE workspace_id = ? {status_clause}
                    AND (?='' OR INSTR(LOWER(filename),?)>0)
                    AND (?='' OR SUBSTR(LOWER(filename),-(LENGTH(?)+1))='.'||?)
                    ORDER BY updated_at DESC,document_id LIMIT ? OFFSET ?""",
                (
                    *filters,
                    search,
                    search.lower(),
                    file_type,
                    file_type,
                    file_type.lower(),
                    -1 if limit is None else limit,
                    offset,
                ),
            )
            return [dict(r) for r in cursor.fetchall()]

    def document_count(self, workspace_id: str) -> int:
        with self._get_connection() as conn:
            return conn.execute(
                "SELECT COUNT(*) FROM documents "
                "WHERE workspace_id=? AND status='active'",
                (workspace_id,),
            ).fetchone()[0]

    def ingestion_reservations(self, workspace_id: str) -> tuple[int, int, int]:
        with self._get_connection() as conn:
            if not conn.execute(
                "SELECT 1 FROM sqlite_master WHERE name='ingestion_files'"
            ).fetchone():
                return (0, 0, 0)
            return tuple(
                conn.execute(
                    """SELECT COUNT(*), COALESCE(SUM(f.size_bytes),0),
                        COALESCE(SUM(f.chunks_total),0)
                   FROM ingestion_files f WHERE f.workspace_id=? AND f.source_path IS
                       NOT NULL
                   AND NOT EXISTS(SELECT 1 FROM documents d WHERE
                       d.workspace_id=f.workspace_id
                                  AND d.document_id=f.document_id AND
                                      d.status='active')""",
                    (workspace_id,),
                ).fetchone()
            )

    def list_versions(
        self, document_id: str, workspace_id: str
    ) -> list[dict[str, Any]]:
        """List all version history records for a document."""
        with self._lock, self._get_connection() as conn:
            cursor = conn.execute(
                """
                SELECT version_id, document_id, workspace_id, version_number,
                       content_hash, filename, file_path, media_type,
                       size_bytes, chunks_indexed, status, created_at
                FROM document_versions
                WHERE document_id = ? AND workspace_id = ?
                ORDER BY version_number DESC
                """,
                (document_id, workspace_id),
            )
            return [dict(r) for r in cursor.fetchall()]

    def remove_version(
        self, workspace_id: str, document_id: str, version_id: str
    ) -> bool:
        with self._lock, self._get_connection() as conn:
            return bool(
                conn.execute(
                    """DELETE FROM document_versions WHERE workspace_id=? AND
                        document_id=?
                   AND version_id=? AND status='superseded'""",
                    (workspace_id, document_id, version_id),
                ).rowcount
            )

    def set_status(self, document_id: str, workspace_id: str, status: str) -> bool:
        """Update lifecycle status of a document.

        Status options: 'pending', 'active', 'deleting', 'deleted', 'failed'.
        """
        now_iso = datetime.now(UTC).isoformat()
        with self._lock, self._get_connection() as conn:
            cursor = conn.execute(
                """
                UPDATE documents
                SET status = ?, updated_at = ?
                WHERE document_id = ? AND workspace_id = ?
                """,
                (status, now_iso, document_id, workspace_id),
            )
            return cursor.rowcount > 0

    def begin_deletion(self, document_id: str, workspace_id: str) -> None:
        """Hide a document and revoke matching ingestion attempts atomically."""
        with self._lock, self._get_connection() as conn:
            conn.execute("BEGIN IMMEDIATE")
            conn.execute(
                "UPDATE documents SET status='deleting', updated_at=? "
                "WHERE workspace_id=? AND document_id=? AND status!='deleted'",
                (datetime.now(UTC).isoformat(), workspace_id, document_id),
            )
            if not conn.execute(
                "SELECT 1 FROM sqlite_master WHERE name='ingestion_files'"
            ).fetchone():
                return
            conn.execute(
                "DELETE FROM ingestion_embedding_steps WHERE file_id IN "
                "(SELECT id FROM ingestion_files "
                "WHERE workspace_id=? AND document_id=?)",
                (workspace_id, document_id),
            )
            conn.execute(
                "UPDATE ingestion_files SET state='cancelled', analytics_ready=0, "
                "error_code='document_deleted', message='The document was removed.', "
                "extracted=NULL, extraction_bytes=0, chunks_total=0, "
                "chunks_completed=0, next_attempt_at=0, updated_at=? "
                "WHERE workspace_id=? AND document_id=? "
                "AND (state!='cancelled' OR source_path IS NOT NULL)",
                (time(), workspace_id, document_id),
            )

    def delete_document(
        self,
        document_id: str,
        workspace_id: str,
        hard_delete: bool = False,
        *,
        clear_sources: bool = False,
    ) -> bool:
        """Mark document deleted (or hard delete if specified)."""
        now_iso = datetime.now(UTC).isoformat()
        with self._lock, self._get_connection() as conn:
            if hard_delete:
                cursor = conn.execute(
                    """
                    DELETE FROM documents
                    WHERE document_id = ? AND workspace_id = ?
                    """,
                    (document_id, workspace_id),
                )
                if cursor.rowcount:
                    scrub_deleted_source(conn, workspace_id, document_id)
                return cursor.rowcount > 0

            cursor = conn.execute(
                """
                UPDATE documents
                SET status = 'deleted', updated_at = ?
                WHERE document_id = ? AND workspace_id = ? AND status != 'deleted'
                """,
                (now_iso, document_id, workspace_id),
            )
            if cursor.rowcount and clear_sources:
                conn.execute(
                    "UPDATE documents SET file_path=NULL "
                    "WHERE document_id=? AND workspace_id=?",
                    (document_id, workspace_id),
                )
                conn.execute(
                    """UPDATE document_versions SET file_path=NULL, status='deleted'
                       WHERE document_id=? AND workspace_id=?""",
                    (document_id, workspace_id),
                )
            if cursor.rowcount:
                scrub_deleted_source(conn, workspace_id, document_id)
            return cursor.rowcount > 0

    def get_active_document_ids(self, workspace_id: str) -> set[str]:
        """Return set of document IDs currently in 'active' status for workspace."""
        with self._lock, self._get_connection() as conn:
            cursor = conn.execute(
                """
                SELECT document_id FROM documents
                WHERE workspace_id = ? AND status = 'active'
                """,
                (workspace_id,),
            )
            return {row["document_id"] for row in cursor.fetchall()}

    def index_visibility(self, workspace_id: str) -> tuple[list[str], list[str]]:
        """Return active generations and IDs whose legacy vectors are hidden."""
        with self._lock, self._get_connection() as conn:
            rows = conn.execute(
                """SELECT document_id, index_generation, status FROM documents
                   WHERE workspace_id = ?
                     AND (index_generation IS NOT NULL OR status != 'active')""",
                (workspace_id,),
            ).fetchall()
        return (
            [row["index_generation"] for row in rows if row["status"] == "active"],
            [row["document_id"] for row in rows],
        )

    def retained_bytes(self, workspace_id: str) -> int:
        """Count retained active and historical version files once per path."""
        with self._lock, self._get_connection() as conn:
            row = conn.execute(
                """SELECT COALESCE(SUM(bytes), 0) FROM (
                    SELECT MAX(v.size_bytes) AS bytes
                    FROM document_versions v
                    JOIN documents d USING (document_id, workspace_id)
                    WHERE d.workspace_id = ? AND d.status != 'deleted'
                      AND v.file_path IS NOT NULL
                    GROUP BY v.file_path
                )""",
                (workspace_id,),
            ).fetchone()
        return int(row[0])

    def has_documents(self, workspace_id: str) -> bool:
        """Return True if metadata store has any document records for this workspace."""
        with self._lock, self._get_connection() as conn:
            cursor = conn.execute(
                "SELECT 1 FROM documents WHERE workspace_id = ? LIMIT 1",
                (workspace_id,),
            )
            return cursor.fetchone() is not None


_default_store: DocumentMetadataStore | None = None


def get_document_metadata_store() -> DocumentMetadataStore:
    """Return singleton DocumentMetadataStore."""
    global _default_store  # noqa: PLW0603
    if _default_store is None:
        _default_store = DocumentMetadataStore()
    return _default_store
