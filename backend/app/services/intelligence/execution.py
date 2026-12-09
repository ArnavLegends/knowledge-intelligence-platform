"""Observed coverage and limitations, shared across execution surfaces."""

import uuid
from collections.abc import Iterable
from typing import Any

from pydantic import BaseModel, Field


class UncoveredDocument(BaseModel):
    document_id: str
    filename: str
    reason: str


class ExecutionRecord(BaseModel):
    execution_id: str = Field(default_factory=lambda: uuid.uuid4().hex)
    intent: str
    intent_confidence: float | None = None
    strategy: str
    status: str = "complete"
    available_document_ids: list[str] = Field(default_factory=list)
    selected_document_ids: list[str] = Field(default_factory=list)
    ready_document_ids: list[str] = Field(default_factory=list)
    workspace_ready_document_ids: list[str] = Field(default_factory=list)
    candidate_document_ids: list[str] = Field(default_factory=list)
    examined_document_ids: list[str] = Field(default_factory=list)
    attempted_document_ids: list[str] = Field(default_factory=list)
    retrieved_document_ids: list[str] = Field(default_factory=list)
    represented_document_ids: list[str] = Field(default_factory=list)
    cited_document_ids: list[str] = Field(default_factory=list)
    reused_document_ids: list[str] = Field(default_factory=list)
    historical_execution_id: str | None = None
    reconciled_document_count: int = 0
    coverage_required: bool = False
    document_generations: dict[str, str] = Field(default_factory=dict)
    uncovered_documents: list[UncoveredDocument] = Field(default_factory=list)
    excluded_documents: list[UncoveredDocument] = Field(default_factory=list)
    limitations: list[str] = Field(default_factory=list)
    timings: dict[str, float] = Field(default_factory=dict)
    calculation_ids: list[str] = Field(default_factory=list)
    provider_status: dict[str, str] = Field(default_factory=dict)

    def explain(self, list_documents: bool = True) -> str:
        examined = self.examined_document_ids or self.attempted_document_ids
        counts = (
            f"The previous run found {len(self.available_document_ids)} "
            "available documents, "
            f"selected {len(self.selected_document_ids)}, and identified "
            f"{len(self.ready_document_ids)} as searchable within that scope. "
        )
        if self.candidate_document_ids:
            counts += (
                f"The search targeted {len(self.candidate_document_ids)} documents. "
            )
        if examined:
            counts += f"It explicitly examined {len(examined)} documents. "
        counts += (
            "It retrieved evidence from "
            f"{len(self.retrieved_document_ids)}, used evidence from "
            f"{len(self.represented_document_ids)} in synthesis, and cited "
            f"{len(self.cited_document_ids)}."
        )
        omitted = [*self.uncovered_documents, *self.excluded_documents]
        details = []
        if omitted:
            if list_documents:
                details.extend(
                    f"- {doc.filename} — {doc.reason}" for doc in omitted[:12]
                )
            if not list_documents or len(omitted) > 12:
                details.append(
                    "Open execution coverage for the full document breakdown."
                )
        if self.coverage_required and self.uncovered_documents:
            details.append(
                "You can continue with the uncovered documents in this conversation."
            )
        return "\n\n".join((counts, "\n".join(details))) if details else counts


def generation(document: dict[str, Any]) -> str:
    return str(document.get("index_generation") or document.get("active_version") or "")


def coverage(
    *,
    intent: str,
    strategy: str,
    documents: list[dict[str, Any]],
    selected: Iterable[str],
    attempted: Iterable[str] = (),
    candidates: Iterable[str] = (),
    examined: Iterable[str] = (),
    retrieved: Iterable[str] = (),
    represented: Iterable[str] = (),
    cited: Iterable[str] = (),
    reasons: dict[str, str] | None = None,
    coverage_required: bool = False,
    assessed: Iterable[str] = (),
    **details: Any,
) -> ExecutionRecord:
    available = {doc["document_id"]: doc for doc in documents}
    scope = list(dict.fromkeys(selected))
    ready_in_workspace = {
        doc_id for doc_id, doc in available.items() if doc.get("status") == "active"
    }
    ready = ready_in_workspace.intersection(scope)
    outside = available.keys() - set(scope)
    attempted_ids, retrieved_ids, represented_ids, cited_ids = (
        set(collection) for collection in (attempted, retrieved, represented, cited)
    )
    candidate_ids = set(candidates)
    examined_ids = set(examined)
    covered = set(assessed) | cited_ids
    uncovered = []
    for doc_id in scope:
        if doc_id in covered:
            continue
        reason = (reasons or {}).get(doc_id)
        if reason is None:
            if doc_id not in ready:
                reason = "Document was unavailable for search."
            elif doc_id not in attempted_ids | candidate_ids | examined_ids:
                reason = "The previous run did not search this document."
            elif doc_id not in retrieved_ids:
                reason = "No evidence was returned from this document."
            elif doc_id not in represented_ids:
                reason = "Retrieved evidence was outside the synthesis context."
            else:
                reason = "Synthesis did not cite the document."
        uncovered.append(
            UncoveredDocument(
                document_id=doc_id,
                filename=available.get(doc_id, {}).get(
                    "filename", "Unavailable document"
                ),
                reason=reason,
            )
        )
    return ExecutionRecord(
        intent=intent,
        strategy=strategy,
        available_document_ids=list(available),
        selected_document_ids=scope,
        ready_document_ids=sorted(ready),
        workspace_ready_document_ids=sorted(ready_in_workspace),
        candidate_document_ids=sorted(candidate_ids),
        examined_document_ids=sorted(examined_ids),
        attempted_document_ids=sorted(attempted_ids),
        retrieved_document_ids=sorted(retrieved_ids),
        represented_document_ids=sorted(represented_ids),
        cited_document_ids=sorted(cited_ids),
        coverage_required=coverage_required,
        document_generations={
            doc_id: generation(available[doc_id])
            for doc_id in scope
            if doc_id in available
        },
        uncovered_documents=uncovered,
        excluded_documents=[
            UncoveredDocument(
                document_id=doc_id,
                filename=available[doc_id]["filename"],
                reason="Outside the selected scope.",
            )
            for doc_id in available
            if doc_id in outside
        ],
        **details,
    )
