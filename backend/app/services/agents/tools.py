"""Allowlisted read-only internal tool registry for the agentic engine."""

from __future__ import annotations

from dataclasses import dataclass

from app.services.agents.evidence import EvidenceLedger
from app.services.agents.models import (
    AgentAction,
    InspectEvidenceAction,
    ListDocumentsAction,
    SearchDocumentAction,
    SearchKnowledgeAction,
)
from app.services.documents.metadata_store import DocumentMetadataStore
from app.services.retrieval.models import RetrievalQuery
from app.services.retrieval.service import RetrievalService


class ToolAuthorizationError(Exception):
    """Raised when a tool call violates workspace or document ownership."""


@dataclass
class ToolResult:
    """Normalized observation returned from a read-only tool."""

    observation: str
    result_count: int
    is_retrieval: bool = False


class AgentToolRegistry:
    """Executes allowlisted read-only tools scoped to a validated workspace."""

    def __init__(
        self,
        workspace_id: str,
        retrieval_service: RetrievalService,
        metadata_store: DocumentMetadataStore,
        ledger: EvidenceLedger,
        permitted_document_ids: list[str] | None = None,
        max_observation_chars: int = 4000,
    ) -> None:
        self._workspace_id = workspace_id
        self._retrieval = retrieval_service
        self._metadata = metadata_store
        self._ledger = ledger
        self._permitted_ids = (
            set(permitted_document_ids) if permitted_document_ids else None
        )
        self._max_obs_chars = max_observation_chars
        self._filename_cache: dict[str, str] = {}

    def _get_active_docs(self) -> list[dict]:
        docs = self._metadata.list_documents(self._workspace_id, status="active")
        if self._permitted_ids is not None:
            docs = [d for d in docs if d["document_id"] in self._permitted_ids]
        for d in docs:
            self._filename_cache[d["document_id"]] = d["filename"]
        return docs

    def execute(self, action: AgentAction, action_ref: str) -> ToolResult:
        """Execute a validated read-only tool action."""
        if isinstance(action, ListDocumentsAction):
            return self._list_documents()
        if isinstance(action, SearchKnowledgeAction):
            return self._search_knowledge(action, action_ref)
        if isinstance(action, SearchDocumentAction):
            return self._search_document(action, action_ref)
        if isinstance(action, InspectEvidenceAction):
            return self._inspect_evidence(action)
        raise ToolAuthorizationError(
            f"Unsupported tool: {getattr(action, 'tool', 'unknown')}"
        )

    def _list_documents(self) -> ToolResult:
        docs = self._get_active_docs()
        if not docs:
            return ToolResult(
                observation="No active documents found in this workspace.",
                result_count=0,
            )
        lines = [
            f"- document_id={d['document_id']} | filename={d['filename']} | "
            f"chunks={d.get('chunk_count', 0)}"
            for d in docs[:30]
        ]
        obs = "Authorized workspace documents:\n" + "\n".join(lines)
        return ToolResult(
            observation=obs[: self._max_obs_chars], result_count=len(docs)
        )

    def _search_knowledge(
        self, action: SearchKnowledgeAction, action_ref: str
    ) -> ToolResult:
        active_docs = self._get_active_docs()
        if not active_docs:
            return ToolResult(
                observation="Workspace has no active documents to search.",
                result_count=0,
                is_retrieval=True,
            )
        active_ids = {d["document_id"] for d in active_docs}
        chunks = self._retrieval.search(
            RetrievalQuery(
                text=action.query,
                workspace_id=self._workspace_id,
                top_k=action.top_k,
            )
        )
        chunks = [c for c in chunks if c.document_id in active_ids]
        added = self._ledger.add_chunks(
            chunks, action_ref=action_ref, filename_map=self._filename_cache
        )
        if not chunks:
            return ToolResult(
                observation=f"No matching passages found for query: {action.query}",
                result_count=0,
                is_retrieval=True,
            )
        lines = [
            f"[{r.evidence_id}] ({r.filename}, "
            f"score={r.score:.3f}): {r.content[:200]}..."
            if r.score is not None
            else f"[{r.evidence_id}] ({r.filename}): {r.content[:220]}..."
            for r in added
        ]
        if not lines:
            obs = f"Retrieved {len(chunks)} passages (all already in evidence ledger)."
        else:
            obs = f"Retrieved {len(added)} new evidence items:\n" + "\n".join(lines)
        return ToolResult(
            observation=obs[: self._max_obs_chars],
            result_count=len(chunks),
            is_retrieval=True,
        )

    def _search_document(
        self, action: SearchDocumentAction, action_ref: str
    ) -> ToolResult:
        active_docs = self._get_active_docs()
        active_ids = {d["document_id"] for d in active_docs}
        if action.document_id not in active_ids:
            raise ToolAuthorizationError(
                f"Document '{action.document_id}' is not authorized in this workspace."
            )
        chunks = self._retrieval.search(
            RetrievalQuery(
                text=action.query,
                workspace_id=self._workspace_id,
                top_k=action.top_k,
                document_id=action.document_id,
            )
        )
        added = self._ledger.add_chunks(
            chunks, action_ref=action_ref, filename_map=self._filename_cache
        )
        if not chunks:
            return ToolResult(
                observation=f"No matching passages in document {action.document_id}.",
                result_count=0,
                is_retrieval=True,
            )
        lines = [
            f"[{r.evidence_id}] ({r.filename}): {r.content[:220]}..." for r in added
        ]
        obs = (
            f"Retrieved {len(added)} new evidence items from {action.document_id}:\n"
            + "\n".join(lines)
            if lines
            else f"Retrieved {len(chunks)} passages (all already in evidence ledger)."
        )
        return ToolResult(
            observation=obs[: self._max_obs_chars],
            result_count=len(chunks),
            is_retrieval=True,
        )

    def _inspect_evidence(self, action: InspectEvidenceAction) -> ToolResult:
        lines: list[str] = []
        for ev_id in action.evidence_ids:
            rec = self._ledger.get(ev_id)
            if rec is None:
                lines.append(f"[{ev_id}]: Not found in authorized evidence ledger.")
            else:
                lines.append(
                    f"[{rec.evidence_id}] ({rec.filename}, doc_id={rec.document_id}):\n"
                    f"{rec.content}"
                )
        obs = "\n\n".join(lines)
        return ToolResult(
            observation=obs[: self._max_obs_chars], result_count=len(lines)
        )
