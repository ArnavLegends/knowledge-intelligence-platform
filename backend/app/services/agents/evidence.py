"""Request-local evidence ledger and citation validation."""

from __future__ import annotations

import re
from dataclasses import dataclass

from app.services.agents.models import EvidenceItemOut
from app.services.analytics.models import AnalyticsResult
from app.services.intelligence.citations import normalize_citations
from app.services.rag.context import sanitize_context_text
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
    metadata: dict[str, str | int]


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

    def document_ids(self, evidence_ids: set[str] | None = None) -> set[str]:
        return {
            r.document_id
            for r in self._records
            if evidence_ids is None or r.evidence_id in evidence_ids
        }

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
            if not chunk.document_id or not chunk.text:
                continue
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
                metadata={
                    name: value
                    for name, value in chunk.metadata.items()
                    if name
                    in {
                        "page",
                        "sheet",
                        "slide",
                        "row",
                        "chunk_index",
                        "section",
                        "json_path",
                        "excerpts_sampled",
                        "document_chunks",
                        "document_topics",
                    }
                    and isinstance(value, (str, int))
                },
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
                metadata=r.metadata,
            )
            for r in self._records
        ]

    def build_bounded_context(self) -> str:
        """Assemble bounded, instruction-isolated evidence context for synthesis."""
        context, _ = self.context_with_ids()
        return context

    def context_with_ids(self) -> tuple[str, set[str]]:
        """Give each represented document a share of the synthesis context."""
        groups: dict[str, list[EvidenceRecord]] = {}
        for record in self._records:
            groups.setdefault(record.document_id, []).append(record)
        if not groups:
            return "", set()
        share = self._max_context_chars // len(groups)
        parts: list[str] = []
        included: set[str] = set()
        for records in groups.values():
            remaining = share
            for r in records:
                header = (
                    f"[{r.evidence_id}] (doc={r.filename}, doc_id={r.document_id})\n"
                )
                if topics := r.metadata.get("document_topics"):
                    header += f"Outline topics: {topics}\n"
                available = remaining - len(header) - 2
                if available < 80:
                    break
                excerpt = sanitize_context_text(r.content[:available])[:available]
                parts.append(f"{header}{excerpt}\n")
                included.add(r.evidence_id)
                remaining = available - len(excerpt)
        return "\n".join(parts), included

    def validate_citations(
        self, text: str, allowed_ids: set[str] | None = None
    ) -> tuple[str, list[str], bool]:
        """Validate citation IDs in synthesized text against the ledger.

        Returns (cleaned_text, warnings, has_valid_citations).
        Unknown citation IDs are replaced with [unsupported-ref: E#] and flagged.
        """
        text = normalize_citations(text)
        found_ids = set(_CITATION_PATTERN.findall(text))
        allowed = set(self._by_id) if allowed_ids is None else allowed_ids
        valid_ids = found_ids & allowed
        unknown = sorted(found_ids - allowed)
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

    def cited_document_ids(self, text: str, allowed_ids: set[str]) -> set[str]:
        references = set(_CITATION_PATTERN.findall(normalize_citations(text)))
        return self.document_ids(references & allowed_ids)

    def has_paired_citations(self, text: str, allowed_ids: set[str]) -> bool:
        """A relationship needs references to distinct documents in one statement."""
        return any(
            len(self.cited_document_ids(statement, allowed_ids)) >= 2
            for statement in re.split(r"\n+|(?<=[.!?])\s+(?=[A-Z])", text)
        )

    def citation_diagram(self, report: str, included: set[str]):
        from app.services.agents.blocks import DiagramBlock, DiagramEdge, DiagramNode

        cited = set(_CITATION_PATTERN.findall(report)) & included
        records = [record for record in self._records if record.evidence_id in cited][
            :12
        ]
        if not records:
            return None
        names = {}
        for record in records:
            if record.document_id not in names:
                names[record.document_id] = (
                    f"document_{len(names) + 1}",
                    record.filename[:80],
                )
        return DiagramBlock(
            title="Citations and their source documents",
            is_verified_source=True,
            nodes=[
                DiagramNode(id=node_id, label=label)
                for node_id, label in names.values()
            ]
            + [
                DiagramNode(id=record.evidence_id, label=record.evidence_id)
                for record in records
            ],
            edges=[
                DiagramEdge(
                    source=record.evidence_id, target=names[record.document_id][0]
                )
                for record in records
            ],
        )


class CalculationLedger:
    """Request-local ledger for deterministic AnalyticsResult records."""

    def __init__(self) -> None:
        self._results: list[AnalyticsResult] = []

    @property
    def count(self) -> int:
        return len(self._results)

    def add(self, result: AnalyticsResult) -> None:
        self._results.append(result)

    @property
    def results(self) -> list[AnalyticsResult]:
        return list(self._results)

    def build_context(self) -> str:
        if not self._results:
            return ""
        lines = []
        for r in self._results:
            lines.append(
                f"[{r.calculation_id}] op={r.operation}, doc={r.document_id}, "
                f"rows={r.row_count}, complete={r.is_complete}, "
                f"values={str(r.values)[:1200]}, "
                f"sample_rows={str(r.table_rows[:5])[:600]}"
            )
        return "\n".join(lines)

    def to_blocks(self) -> list:
        """Convert verified deterministic calculations into typed ResponseBlocks."""
        from app.services.agents.blocks import ChartBlock, MetricBlock, TableBlock

        blocks = []
        for r in self._results:
            for key, label in {
                "result": r.operation.replace("_", " "),
                "growth_percent": "Growth (%)",
                "highest_period": "Highest period",
                "pearson_r": "Pearson r",
            }.items():
                if r.values.get(key) is not None:
                    blocks.append(
                        MetricBlock(
                            label=label,
                            value=str(r.values[key])[:100],
                            source_ref=r.calculation_id,
                        )
                    )
            stats = r.values.get("numeric_summary", {})
            rows = (
                [{"column": column, **values} for column, values in stats.items()][:100]
                if stats
                else r.table_rows
            )
            if rows:
                cols = list(rows[0].keys())[:30]
                blocks.append(
                    TableBlock(
                        title=f"{r.operation} results",
                        columns=cols,
                        rows=[{c: row.get(c) for c in cols} for row in rows],
                        source_ref=r.calculation_id,
                    )
                )
                if (
                    (
                        r.operation == "period_comparison"
                        or r.operation.startswith("group_by")
                    )
                    and len(cols) >= 2
                    and any(isinstance(row.get(cols[1]), (int, float)) for row in rows)
                ):
                    blocks.append(
                        ChartBlock(
                            chart_type="line"
                            if r.operation == "period_comparison"
                            else "bar",
                            title=f"{cols[1]} by {cols[0]}"[:150],
                            x_key=cols[0][:64],
                            y_key=cols[1][:64],
                            data=rows,
                            source_ref=r.calculation_id,
                        )
                    )
        return blocks
