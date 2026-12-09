"""Run deterministic parsing, chunking and lexical retrieval on synthetic files."""

import argparse
import json
from dataclasses import dataclass
from pathlib import Path
from statistics import mean
from time import perf_counter

from app.services.chunking.chunkers.fixed_size import FixedSizeChunker
from app.services.chunking.service import ChunkingService
from app.services.documents.service import DocumentIngestionService
from app.services.retrieval.models import RetrievedChunk
from evaluation.bm25 import BM25Index
from evaluation.mixed_format_fixtures import build_fixtures
from evaluation.run_local_embedding_benchmark import ranking_metrics

_TOP_K = 5
_CHUNK_SIZE = 240
_CHUNK_OVERLAP = 48


@dataclass(frozen=True)
class EvidenceLabel:
    alias: str
    marker: str
    locator: tuple[tuple[str, int | str], ...]


@dataclass(frozen=True)
class Case:
    case_id: str
    scenario: str
    query: str
    evidence: tuple[EvidenceLabel, ...] = ()


_ACTUAL = EvidenceLabel(
    "quarterly-actual", "Quarter=Q4 | Actual Revenue=21", (("line", 1),)
)
_FORECAST = EvidenceLabel(
    "quarterly-forecast", "QF-JJ17 | Q4 | 26", (("sheet", "ScenarioForecast"),)
)
_CASES = (
    Case(
        "contradictory-retention-policies",
        "contradictory versions",
        "ORION telemetry retention storage policy 2025 2026",
        (
            EvidenceLabel("retention-2025", "180 days", (("page", 1),)),
            EvidenceLabel(
                "retention-2026", "90 days", (("section", 1), ("structure", "table"))
            ),
        ),
    ),
    Case(
        "topical-overlap",
        "exact concept within a shared project",
        "ORION Harmonic Beacon backup transmitter",
        (EvidenceLabel("orientation", "channel Delta", (("slide", 1),)),),
    ),
    Case(
        "quarterly-actual",
        "tabular factual retrieval",
        "Actual Revenue Q4 Quarter",
        (_ACTUAL,),
    ),
    Case(
        "quarterly-forecast",
        "spreadsheet factual retrieval",
        "QF-JJ17 Projected Revenue Q4",
        (_FORECAST,),
    ),
    Case(
        "quarterly-comparison",
        "cross-document factual retrieval",
        "Actual Revenue Q4 QF-JJ17 Projected Revenue",
        (_ACTUAL, _FORECAST),
    ),
    Case(
        "vendor-owner",
        "mixed-language uncommon name",
        "Zorya Ilyin aprobación VND-R4X7",
        (EvidenceLabel("vendor-register", "Zorya Ilyin", (("path", "$.lead"),)),),
    ),
    Case(
        "near-duplicate-order",
        "long document and near-duplicate version",
        "HMX-4301 tungsten actuator",
        (EvidenceLabel("maintenance", "HMX-4301", (("line", 101), ("line_end", 125))),),
    ),
    Case("missing-identifier", "out-of-corpus identifier", "QZXV-8320"),
)
_OCR_CASE = Case(
    "scanned-manual-ocr",
    "opt-in OCR retrieval",
    "Saffron Gate amber lens",
    (
        EvidenceLabel(
            "scanned-manual", "amber lens", (("page", 1), ("extraction", "ocr"))
        ),
    ),
)


def _unique_documents(chunks: list[RetrievedChunk]) -> dict[str, RetrievedChunk]:
    unique = {}
    for chunk in chunks:
        if chunk.document_id is not None:
            unique.setdefault(chunk.document_id, chunk)
    return unique


def _reference(
    label: EvidenceLabel, document_id: str, chunk: RetrievedChunk | None
) -> dict:
    expected = dict(label.locator)
    actual = {key: chunk.metadata.get(key) for key in expected} if chunk else {}
    return {
        "alias": label.alias,
        "document_id": document_id,
        "expected_marker": label.marker,
        "expected_locator": expected,
        "actual_locator": actual,
        "retrieved_chunk_id": chunk.id if chunk else None,
        "retrieved_chunk_text": chunk.text if chunk else None,
        "valid": bool(
            chunk
            and actual == expected
            and label.marker.casefold() in chunk.text.casefold()
        ),
    }


def run_evaluation(*, ocr_enabled: bool = False) -> dict:
    """Return per-source and per-case evidence with unique-document metrics."""
    started = perf_counter()
    ingestion = DocumentIngestionService(max_upload_bytes=4 * 1024 * 1024)
    chunker = ChunkingService(FixedSizeChunker(_CHUNK_SIZE, _CHUNK_OVERLAP))
    aliases = {}
    indexed = set()
    all_chunks = []
    sources = []
    for fixture in build_fixtures():
        document = ingestion.ingest(
            fixture.filename,
            fixture.content,
            password=fixture.password,
            ocr=ocr_enabled and fixture.alias == "scanned-manual",
        )
        aliases[fixture.alias] = document.id
        chunks = chunker.chunk_document(document)
        if chunks and document.id not in indexed:
            indexed.add(document.id)
            all_chunks.extend(chunks)
        sources.append(
            {
                "alias": fixture.alias,
                "filename": fixture.filename,
                "document_id": document.id,
                "bytes": len(fixture.content),
                "media_type": document.media_type,
                "chunks": len(chunks),
                "completeness": document.metadata["completeness"],
                "encryption": document.metadata.get("encryption"),
                "ocr_mean_confidence": document.metadata.get("ocr_mean_confidence"),
                "warnings": document.metadata.get("warnings", ""),
            }
        )

    index = BM25Index()
    index.index_chunks(all_chunks)
    rankings = []
    cases = []
    positive_cases = []
    case_plan = (*_CASES, _OCR_CASE) if ocr_enabled else _CASES
    for case in case_plan:
        unique = _unique_documents(index.search(case.query, top_k=len(all_chunks)))
        retrieved_ids = list(unique)[:_TOP_K]
        expected_ids = {aliases[label.alias] for label in case.evidence}
        references = [
            _reference(
                label,
                aliases[label.alias],
                unique.get(aliases[label.alias])
                if aliases[label.alias] in retrieved_ids
                else None,
            )
            for label in case.evidence
        ]
        coverage = (
            len(expected_ids.intersection(retrieved_ids)) / len(expected_ids)
            if expected_ids
            else None
        )
        precision = (
            len(expected_ids.intersection(retrieved_ids)) / len(retrieved_ids)
            if retrieved_ids
            else 0
        )
        result = {
            "case_id": case.case_id,
            "scenario": case.scenario,
            "query": case.query,
            "expected_document_ids": sorted(expected_ids),
            "ranked_document_ids": retrieved_ids,
            "required_document_coverage_at_5": coverage,
            "unique_document_precision_at_5": precision if expected_ids else None,
            "reference_checks": references,
            "lexical_abstention": not retrieved_ids if not expected_ids else None,
        }
        if expected_ids:
            rankings.append((list(unique), expected_ids))
            positive_cases.append(result)
        cases.append(result)

    all_references = [ref for row in positive_cases for ref in row["reference_checks"]]
    return {
        "evaluation": "mixed-format-retrieval-v1",
        "scope": "Synthetic ingestion and exact reference checks using deterministic BM25",
        "ocr_requested": ocr_enabled,
        "chunk_size": _CHUNK_SIZE,
        "chunk_overlap": _CHUNK_OVERLAP,
        "source_count": len(sources),
        "indexed_document_ids": sorted(indexed),
        "indexed_chunk_count": len(all_chunks),
        "sources": sources,
        "cases": cases,
        "metrics": {
            **ranking_metrics(rankings),
            "full_required_document_coverage_rate": mean(
                row["required_document_coverage_at_5"] == 1 for row in positive_cases
            ),
            "unique_document_precision_at_5": mean(
                row["unique_document_precision_at_5"] for row in positive_cases
            ),
            "reference_validity_rate": mean(ref["valid"] for ref in all_references),
            "valid_references": sum(ref["valid"] for ref in all_references),
            "expected_references": len(all_references),
            "lexical_abstention_rate": mean(
                row["lexical_abstention"]
                for row in cases
                if row["lexical_abstention"] is not None
            ),
            "provider_calls": 0,
        },
        "elapsed_ms": (perf_counter() - started) * 1000,
    }


def main() -> None:
    cli = argparse.ArgumentParser(description=__doc__)
    cli.add_argument(
        "--ocr", action="store_true", help="Include a real OCR retrieval case."
    )
    cli.add_argument("--output", type=Path, help="Write JSON results to this file.")
    args = cli.parse_args()
    result = json.dumps(
        run_evaluation(ocr_enabled=args.ocr), ensure_ascii=False, indent=2
    )
    if args.output:
        args.output.write_text(result + "\n", encoding="utf-8")
    else:
        print(result)


if __name__ == "__main__":
    main()
