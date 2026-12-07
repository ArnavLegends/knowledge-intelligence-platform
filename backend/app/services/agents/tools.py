"""Allowlisted read-only internal tool registry for the agentic engine."""

from __future__ import annotations

from dataclasses import dataclass

from app.services.agents.evidence import CalculationLedger, EvidenceLedger
from app.services.agents.models import (
    AgentAction,
    AggregateDataAction,
    AnalyzeDatasetAction,
    GroupByAction,
    InspectDatasetAction,
    InspectEvidenceAction,
    ListDocumentsAction,
    SearchDocumentAction,
    SearchKnowledgeAction,
)
from app.services.analytics import AggregateOp, StructuredDataEngine
from app.services.documents.metadata_store import DocumentMetadataStore
from app.services.documents.storage import LocalDocumentStorage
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
        document_storage: LocalDocumentStorage | None = None,
        analytics_engine: StructuredDataEngine | None = None,
        calc_ledger: CalculationLedger | None = None,
        direct_workspace_search: bool = False,
    ) -> None:
        self._workspace_id = workspace_id
        self._retrieval = retrieval_service
        self._metadata = metadata_store
        self._ledger = ledger
        self._permitted_ids = (
            set(permitted_document_ids) if permitted_document_ids else None
        )
        self._max_obs_chars = max_observation_chars
        self._storage = document_storage
        self._analytics = analytics_engine or StructuredDataEngine()
        self._calc_ledger = (
            calc_ledger if calc_ledger is not None else CalculationLedger()
        )
        self._filename_cache: dict[str, str] = {}
        self._direct_workspace_search = direct_workspace_search
        self._inventory: list[dict] | None = None

    def _get_active_docs(self) -> list[dict]:
        if self._inventory is not None:
            return self._inventory
        docs = self._metadata.list_documents(self._workspace_id, status="active")
        if self._permitted_ids is not None:
            docs = [d for d in docs if d["document_id"] in self._permitted_ids]
        for d in docs:
            self._filename_cache[d["document_id"]] = d["filename"]
        self._inventory = docs
        return docs

    def authorized_document_ids(self) -> list[str]:
        return [doc["document_id"] for doc in self._get_active_docs()]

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
        if isinstance(
            action,
            (
                InspectDatasetAction,
                AggregateDataAction,
                GroupByAction,
                AnalyzeDatasetAction,
            ),
        ):
            return self._run_analytics(action)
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
        active_ids = (
            None
            if self._direct_workspace_search
            else set(self.authorized_document_ids())
        )
        if active_ids is not None and not active_ids:
            return ToolResult(
                observation="Workspace has no active documents to search.",
                result_count=0,
                is_retrieval=True,
            )
        chunks = self._retrieval.search(
            RetrievalQuery(
                text=action.query,
                workspace_id=self._workspace_id,
                top_k=action.top_k,
                filters={"document_id": sorted(active_ids)}
                if self._permitted_ids and active_ids
                else None,
            )
        )
        if active_ids is not None:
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
        chunks = [chunk for chunk in chunks if chunk.document_id == action.document_id]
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

    def _run_analytics(
        self,
        action: InspectDatasetAction
        | AggregateDataAction
        | GroupByAction
        | AnalyzeDatasetAction,
    ) -> ToolResult:
        active_docs = self._get_active_docs()
        doc_map = {d["document_id"]: d for d in active_docs}
        if action.document_id not in doc_map:
            raise ToolAuthorizationError(
                f"Dataset '{action.document_id}' is not authorized in this workspace."
            )
        if self._storage is None:
            raise ToolAuthorizationError(
                "Document storage is not configured for analytics."
            )

        doc_meta = doc_map[action.document_id]
        filename = doc_meta["filename"]
        raw_bytes = self._storage.read_file(
            self._workspace_id,
            action.document_id,
            filename,
            file_path=doc_meta.get("file_path"),
        )

        if isinstance(action, AnalyzeDatasetAction):
            res = self._analytics.run(action, raw_bytes, filename)
        elif isinstance(action, InspectDatasetAction):
            res = self._analytics.inspect_dataset(
                raw_bytes, filename, action.document_id, action.sheet_name
            )
        elif isinstance(action, AggregateDataAction):
            res = self._analytics.aggregate_data(
                raw_bytes,
                filename,
                action.column,
                AggregateOp(action.op),
                action.document_id,
                action.sheet_name,
            )
        else:
            res = self._analytics.group_by(
                raw_bytes,
                filename,
                action.group_col,
                action.value_col,
                AggregateOp(action.op),
                document_id=action.document_id,
                sheet_name=action.sheet_name,
            )
        self._calc_ledger.add(res)
        obs = (
            f"Calculation {res.calculation_id} ({res.operation}) on {filename}: "
            f"rows={res.row_count}, complete={res.is_complete}, "
            f"values={res.values}, table_rows={res.table_rows}"
        )
        return ToolResult(
            observation=obs[: self._max_obs_chars],
            result_count=len(res.table_rows) or 1,
        )
