"""Application-facing document indexing and lifecycle orchestration service."""

from __future__ import annotations

import logging
from functools import wraps
from inspect import signature
from threading import RLock
from typing import Any
from uuid import uuid4

from fastapi import Depends

from app.core.config import Settings, get_capacity_profile
from app.core.config import settings as default_settings
from app.core.exceptions import AppException, NotFoundError
from app.core.workspace import get_workspace_id
from app.services.cache.search_cache import SearchCache, get_default_search_cache
from app.services.chunking.chunkers.fixed_size import FixedSizeChunker
from app.services.chunking.service import ChunkingService
from app.services.documents.metadata_store import (
    DocumentMetadataStore,
    get_document_metadata_store,
)
from app.services.documents.models import Document
from app.services.documents.service import DocumentIngestionService
from app.services.documents.storage import LocalDocumentStorage, get_document_storage
from app.services.embeddings.service import EmbeddingService
from app.services.indexing.models import IndexingResult
from app.services.vector_store.service import VectorStoreService

logger = logging.getLogger(__name__)
_workspace_locks = tuple(RLock() for _ in range(64))


def _workspace_mutation(operation):
    params = signature(operation)

    @wraps(operation)
    def guarded(*args, **kwargs):
        request = params.bind(*args, **kwargs)
        workspace_id = request.arguments.get("workspace_id", "default")
        with _workspace_locks[hash(workspace_id) % len(_workspace_locks)]:
            return operation(*args, **kwargs)

    return guarded


class DocumentIndexingService:
    """Orchestrates chunking, embedding, vector storage, and persistent lifecycle."""

    def __init__(
        self,
        chunking_service: ChunkingService,
        embedding_service: EmbeddingService,
        vector_store_service: VectorStoreService,
        settings: Settings | None = None,
        search_cache: SearchCache | None = None,
        metadata_store: DocumentMetadataStore | None = None,
        storage: LocalDocumentStorage | None = None,
    ) -> None:
        self._chunking_service = chunking_service
        self._embedding_service = embedding_service
        self._vector_store_service = vector_store_service
        self._settings = settings or default_settings
        self._search_cache = (
            search_cache if search_cache is not None else get_default_search_cache()
        )
        self._metadata_store = metadata_store or get_document_metadata_store()
        self._storage = storage or get_document_storage()
        self._vector_store_service.metadata_store = self._metadata_store

    def document_exists(self, document_id: str, workspace_id: str = "default") -> bool:
        """Return True if vectors for document exist in workspace or metadata store."""
        if not workspace_id or not workspace_id.strip():
            raise AppException(
                "workspace_id is required.",
                code="missing_workspace_id",
                status_code=400,
            )
        # Check authoritative metadata store first
        doc = self._metadata_store.get_document(document_id, workspace_id)
        if doc and doc["status"] == "active":
            return True
        # Check vector store
        return self._vector_store_service.document_exists(document_id, workspace_id)

    def list_documents(self, workspace_id: str = "default") -> list[dict[str, Any]]:
        """Return distinct documents and metadata belonging to workspace_id."""
        if not workspace_id or not workspace_id.strip():
            raise AppException(
                "workspace_id is required.",
                code="missing_workspace_id",
                status_code=400,
            )

        stored = self._metadata_store.list_documents(workspace_id, status="active")
        if stored:
            return stored

        # Metadata remains authoritative after managed documents are deleted.
        if self._metadata_store.has_documents(workspace_id):
            return []
        return self._vector_store_service.list_documents(workspace_id)

    def list_document_versions(
        self, document_id: str, workspace_id: str = "default"
    ) -> list[dict[str, Any]]:
        """Return version history for a specific document."""
        return self._metadata_store.list_versions(document_id, workspace_id)

    def preview_document(self, document_id: str, workspace_id: str) -> dict[str, Any]:
        meta = self._metadata_store.get_document(document_id, workspace_id)
        if not meta or meta["status"] != "active":
            raise NotFoundError("The document is unavailable in this workspace.")
        try:
            raw = self._storage.read_file(
                workspace_id, document_id, meta["filename"], file_path=meta["file_path"]
            )
        except FileNotFoundError as exc:
            raise NotFoundError(
                "The retained source is unavailable. Re-upload the original document."
            ) from exc
        parsed = DocumentIngestionService().ingest(
            meta["filename"], raw, meta["media_type"]
        )
        return {
            "filename": parsed.filename,
            "text": parsed.text[:24_000],
            "truncated": len(parsed.text) > 24_000,
        }

    @_workspace_mutation
    def delete_document(self, document_id: str, workspace_id: str = "default") -> bool:
        """Delete vectors and persistent files for document strictly in workspace."""
        if not workspace_id or not workspace_id.strip():
            raise AppException(
                "workspace_id is required.",
                code="missing_workspace_id",
                status_code=400,
            )
        if not document_id or not document_id.strip():
            raise AppException(
                "document_id is required.",
                code="missing_document_id",
                status_code=400,
            )

        exists_in_meta = (
            self._metadata_store.get_document(document_id, workspace_id) is not None
        )
        exists_in_vs = self._vector_store_service.document_exists(
            document_id, workspace_id
        )

        if not exists_in_meta and not exists_in_vs:
            return False

        # 1. Transition state to 'deleting' in metadata store to block new queries
        self._metadata_store.set_status(document_id, workspace_id, "deleting")

        # 2. Evict vectors from vector store
        if exists_in_vs:
            self._vector_store_service.delete_document(
                document_id, workspace_id=workspace_id
            )

        # 3. Prune retained raw files if present
        meta = self._metadata_store.get_document(document_id, workspace_id)
        if meta and meta.get("filename"):
            versions = self._metadata_store.list_versions(document_id, workspace_id)
            for filename, path in {
                (record["filename"], record["file_path"])
                for record in [meta, *versions]
            }:
                self._storage.delete_file(
                    workspace_id, document_id, filename, file_path=path
                )

        # 4. Finalize state in metadata store
        self._metadata_store.delete_document(document_id, workspace_id)

        # 5. Invalidate search cache
        if self._search_cache is not None:
            self._search_cache.invalidate_workspace(workspace_id)

        return True

    @_workspace_mutation
    def index_document(
        self,
        document: Document,
        workspace_id: str = "default",
        raw_content: bytes | None = None,
    ) -> IndexingResult:
        """Publish an upload after its raw source and vectors exist."""
        if not workspace_id or not workspace_id.strip():
            raise AppException("workspace_id is required.", status_code=400)
        existing = self._metadata_store.get_document(document.id, workspace_id)
        if existing and existing["status"] == "active":
            generation = existing["index_generation"]
            if generation:
                ids = self._vector_store_service.document_vector_ids(
                    document.id, workspace_id
                )
                indexed = (
                    sum(item.startswith(f"{generation}_") for item in ids)
                    == existing["chunks_indexed"]
                )
            else:
                indexed = self._vector_store_service.document_exists(
                    document.id, workspace_id
                )
            if indexed:
                return IndexingResult(document_id=document.id, chunks_indexed=0)

        return self._publish(document, document.id, workspace_id, raw_content, existing)

    @_workspace_mutation
    def replace_document(
        self,
        document_id: str,
        new_document: Document,
        raw_content: bytes,
        workspace_id: str = "default",
    ) -> IndexingResult:
        """Publish a replacement after staging its source and vectors."""
        existing = self._metadata_store.get_document(document_id, workspace_id)
        if not existing or existing["status"] != "active":
            raise NotFoundError(
                "The original document is unavailable in this workspace."
            )
        return self._publish(
            new_document, document_id, workspace_id, raw_content, existing, replace=True
        )

    @_workspace_mutation
    def reindex_document(
        self, document_id: str, workspace_id: str = "default"
    ) -> IndexingResult:
        """Build a fresh generation from the current retained source."""
        existing = self._metadata_store.get_document(document_id, workspace_id)
        if not existing or existing["status"] != "active":
            raise NotFoundError("The document is unavailable in this workspace.")

        filename = existing["filename"]
        try:
            raw_bytes = self._storage.read_file(
                workspace_id, document_id, filename, file_path=existing["file_path"]
            )
        except FileNotFoundError as exc:
            raise AppException(
                "Re-upload the original file to rebuild this legacy document's index.",
                code="source_file_unavailable",
                status_code=400,
            ) from exc
        ingestion_service = DocumentIngestionService(
            max_upload_bytes=get_capacity_profile(self._settings).max_upload_bytes
        )
        document = ingestion_service.ingest(filename, raw_bytes, existing["media_type"])
        return self._publish(
            document, document_id, workspace_id, None, existing, reindex=True
        )

    def _publish(
        self,
        document: Document,
        document_id: str,
        workspace_id: str,
        raw_content: bytes | None,
        existing: dict[str, Any] | None,
        *,
        replace: bool = False,
        reindex: bool = False,
    ) -> IndexingResult:
        cap = get_capacity_profile(self._settings)
        if (not existing or existing["status"] != "active") and len(
            self.list_documents(workspace_id)
        ) >= cap.max_documents:
            raise AppException(
                f"This workspace can retain up to {cap.max_documents} documents. "
                "Delete one before uploading.",
                code="workspace_document_limit_exceeded",
                status_code=429,
            )
        if raw_content is not None and (
            self._metadata_store.retained_bytes(workspace_id) + len(raw_content)
            > cap.max_workspace_bytes
        ):
            raise AppException(
                "Delete files to free workspace storage before uploading.",
                code="workspace_storage_limit_exceeded",
                status_code=429,
            )
        chunks = self._chunking_service.chunk_document(document)
        if not chunks:
            if raw_content is not None or reindex:
                raise AppException(
                    "This document has no indexable text.",
                    code="empty_document",
                    status_code=400,
                )
            return IndexingResult(document_id=document_id, chunks_indexed=0)

        old_ids = (
            self._vector_store_service.document_vector_ids(document_id, workspace_id)
            if existing
            else []
        )
        if (
            self._vector_store_service.count(workspace_id) - len(old_ids) + len(chunks)
            > cap.max_chunks
        ):
            raise AppException(
                f"This workspace can retain up to {cap.max_chunks} indexed chunks. "
                "Delete files or upload a smaller document.",
                code="workspace_chunk_limit_exceeded",
                status_code=429,
            )

        generation = uuid4().hex if raw_content is not None or reindex else None
        indexed_at = document.ingested_at.isoformat()
        for chunk in chunks:
            chunk.metadata.update(
                workspace_id=workspace_id,
                indexed_at=indexed_at,
                chunk_index=chunk.index,
                media_type=document.media_type,
            )
        embeddings = self._embedding_service.embed_chunks(chunks)
        if len(embeddings) != len(chunks):
            raise AppException(
                "The embedding service returned an incomplete index.", status_code=503
            )
        for emb in embeddings:
            emb.metadata.update(workspace_id=workspace_id, document_id=document_id)
            if generation is not None:
                emb.metadata.update(index_generation=generation, managed_index=True)
                emb.source_id = f"{generation}_{emb.source_id}"

        staged_file = None
        vectors_started = False
        try:
            if raw_content is not None:
                staged_file = self._storage.save_file(
                    workspace_id,
                    document_id,
                    document.filename,
                    raw_content,
                    version=generation,
                )
            vectors_started = True
            self._vector_store_service.store_embeddings(
                embeddings, workspace_id=workspace_id
            )
            publish = (
                self._metadata_store.create_replacement_version
                if replace
                else self._metadata_store.record_document
            )
            publish(
                document_id=document_id,
                workspace_id=workspace_id,
                filename=document.filename,
                content_hash=document.id,
                media_type=document.media_type,
                size_bytes=len(raw_content)
                if raw_content is not None
                else (existing or {}).get("size_bytes", 0),
                chunks_indexed=len(chunks),
                file_path=staged_file or (existing or {}).get("file_path"),
                index_generation=generation,
            )
        except Exception:
            if staged_file:
                self._storage.delete_file(
                    workspace_id, document_id, document.filename, file_path=staged_file
                )
            if vectors_started:
                self._remove_vectors(
                    [item.source_id for item in embeddings], workspace_id
                )
            raise

        new_ids = {item.source_id for item in embeddings}
        self._remove_vectors(
            [item for item in old_ids if item not in new_ids], workspace_id
        )
        if self._search_cache is not None:
            self._search_cache.invalidate_workspace(workspace_id)
        return IndexingResult(document_id=document_id, chunks_indexed=len(chunks))

    def _remove_vectors(self, ids: list[str], workspace_id: str) -> None:
        if ids:
            try:
                self._vector_store_service.delete(ids, workspace_id=workspace_id)
            except Exception:
                logger.warning("Could not remove inactive document vectors.")

    def reindex_workspace(self, workspace_id: str = "default") -> dict[str, Any]:
        """Reindex all active documents with retained source files in a workspace."""
        active_docs = self._metadata_store.list_documents(workspace_id, status="active")
        total = len(active_docs)
        reindexed = 0
        skipped_legacy = 0
        failed = 0

        for doc in active_docs:
            doc_id = doc["document_id"]
            try:
                self.reindex_document(doc_id, workspace_id)
                reindexed += 1
            except AppException as exc:
                if exc.code == "source_file_unavailable":
                    skipped_legacy += 1
                else:
                    failed += 1
            except Exception:
                failed += 1

        return {
            "workspace_id": workspace_id,
            "total_documents": total,
            "reindexed": reindexed,
            "skipped_legacy": skipped_legacy,
            "failed": failed,
        }


def get_indexing_service(
    _workspace_id: str = Depends(get_workspace_id),
) -> DocumentIndexingService:
    """FastAPI dependency that constructs the document indexing service."""
    from app.core.config import settings

    chunking_service = ChunkingService(
        chunker=FixedSizeChunker(
            chunk_size=settings.chunk_size,
            chunk_overlap=settings.chunk_overlap,
        )
    )
    embedding_service = EmbeddingService()
    vector_store_service = VectorStoreService()

    return DocumentIndexingService(
        chunking_service=chunking_service,
        embedding_service=embedding_service,
        vector_store_service=vector_store_service,
        search_cache=get_default_search_cache(),
        metadata_store=get_document_metadata_store(),
        storage=get_document_storage(),
    )
