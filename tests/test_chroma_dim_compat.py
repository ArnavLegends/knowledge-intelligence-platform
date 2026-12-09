"""Regression tests for ChromaDB dimension compatibility and collection preservation."""

from __future__ import annotations

from app.services.vector_store.models import StoredVector
from app.services.vector_store.providers.chroma import ChromaVectorStoreProvider


def test_chroma_preserves_3072_collection_and_routes_768(tmp_path):
    """Existing 3072-dim collection is preserved; 768-dim routes to _768."""
    persist_dir = str(tmp_path / "chroma")
    provider_3072 = ChromaVectorStoreProvider(
        collection_name="knowledge_base",
        persist_directory=persist_dir,
    )
    provider_3072.upsert(
        [
            StoredVector(
                id="v_old",
                document_id="doc_old",
                workspace_id="ws_1",
                text="legacy 3072 vector",
                vector=[0.1] * 3072,
                metadata={"document_id": "doc_old", "workspace_id": "ws_1"},
            )
        ],
        workspace_id="ws_1",
    )

    # Reopen and upsert 768-dim vector
    provider_768 = ChromaVectorStoreProvider(
        collection_name="knowledge_base",
        persist_directory=persist_dir,
    )
    provider_768.upsert(
        [
            StoredVector(
                id="v_new",
                document_id="doc_new",
                workspace_id="ws_1",
                text="new 768 vector",
                vector=[0.2] * 768,
                metadata={"document_id": "doc_new", "workspace_id": "ws_1"},
            )
        ],
        workspace_id="ws_1",
    )

    results = provider_768.search([0.2] * 768, top_k=3, workspace_id="ws_1")
    assert len(results) == 1
    assert results[0].metadata["document_id"] == "doc_new"

    # Original 3072-dim collection is preserved untouched
    legacy_results = provider_3072.search([0.1] * 3072, top_k=3, workspace_id="ws_1")
    assert len(legacy_results) == 1
    assert legacy_results[0].metadata["document_id"] == "doc_old"
