"""Request-local evidence ledger and citation validation."""

from __future__ import annotations

import re
from dataclasses import dataclass

from app.services.agents.models import EvidenceItemOut
from app.services.retrieval.models import RetrievedChunk

_CITATION_PATTERN = re.compile(r"\[(E\d+)\]")


@dataclass
class EvidenceRecord:
    """Internal authorized evidence record."""

    evidence_id: str
    document_id: str
    filename: str
    chunk_id: str
    chunk_index: int | None
    content: str
    score: float | None
    action_ref: str


def estimate_tokens(text: str) -> int:
    """Conservative character-to-token estimator (no remote API call)."""
    if not text:
        return 0
    return max(1, len(text) // 4)


class EvidenceLedger:
    """Request-local ledger deduplicating by (document_id, chunk_id)."""

    def __init__(self, max_items: int = 20, max_context_chars: int = 12000) -> None:
        self._max_items = max_items
        self._max_context_chars = max_context_chars
        self._records: list[EvidenceRecord] = []
        self._seen_keys: set[tuple[str, str]] = set()
        self._by_id: dict[str, EvidenceRecord] = {}

    @property
    def count(self) -> int:
        return len(self._records)

    def add_chunks(
        self,
        chunks: list[RetrievedChunk],
        action_ref: str,
        filename_map: dict[str, str] | None = None,
    ) -> list[EvidenceRecord]:
        """Add authorized retrieval chunks, deduplicating by (document_id, chunk_id)."""
        added: list[EvidenceRecord] = []
        names = filename_map or {}
        for chunk in chunks:
            if len(self._records) >= self._max_items:
                break
            key = (chunk.document_id, chunk.id)
            if key in self._seen_keys:
                continue
            self._seen_keys.add(key)
            ev_id = f"E{len(self._records) + 1}"
            filename = (
                names.get(chunk.document_id)
                or str(chunk.metadata.get("filename") or "")
                or chunk.document_id
            )
            record = EvidenceRecord(
                evidence_id=ev_id,
                document_id=chunk.document_id,
                filename=filename,
                chunk_id=chunk.id,
                chunk_index=chunk.metadata.get("chunk_index"),
                content=chunk.text,
                score=chunk.score,
                action_ref=action_ref,
            )
            self._records.append(record)
            self._by_id[ev_id] = record
            added.append(record)
        return added

    def get(self, evidence_id: str) -> EvidenceRecord | None:
        return self._by_id.get(evidence_id)

    def all_items(self) -> list[EvidenceItemOut]:
        return [
            EvidenceItemOut(
                evidence_id=r.evidence_id,
                document_id=r.document_id,
                filename=r.filename,
                chunk_id=r.chunk_id,
                chunk_index=r.chunk_index,
                content=r.content,
                score=r.score,
                action_ref=r.action_ref,
            )
            for r in self._records
        ]

    def build_bounded_context(self) -> str:
        """Assemble bounded, instruction-isolated evidence context for synthesis."""
        parts: list[str] = []
        total_chars = 0
        for r in self._records:
            block = (
                f"[{r.evidence_id}] (doc={r.filename}, doc_id={r.document_id}, "
                f"chunk={r.chunk_index if r.chunk_index is not None else r.chunk_id})\n"
                f"{r.content}\n"
            )
            if total_chars + len(block) > self._max_context_chars:
                break
            parts.append(block)
            total_chars += len(block)
        return "\n".join(parts)

    def validate_citations(self, text: str) -> tuple[str, list[str], bool]:
        """Validate citation IDs in synthesized text against the ledger.

        Returns (cleaned_text, warnings, has_valid_citations).
        Unknown citation IDs are replaced with [unsupported-ref: E#] and flagged.
        """
        found_ids = set(_CITATION_PATTERN.findall(text))
        valid_ids = [cid for cid in found_ids if cid in self._by_id]
        unknown = sorted(cid for cid in found_ids if cid not in self._by_id)
        warnings: list[str] = []
        cleaned = text

        if unknown:
            for cid in unknown:
                cleaned = cleaned.replace(f"[{cid}]", f"[unsupported-ref: {cid}]")
            warnings.append(
                "Removed unknown citation reference(s) not present in authorized "
                f"evidence ledger: {', '.join(unknown)}"
            )

        if self._records and not valid_ids:
            warnings.append(
                "Report contains no valid evidence citations despite "
                "available ledger records."
            )

        return cleaned, warnings, bool(valid_ids)
