"""Reproduce SQLite passage indexing measurements without a model provider."""

import argparse
import json
import statistics
import tempfile
import time
from pathlib import Path

from app.core.config import settings
from app.core.workspace_registry import WorkspaceRegistry
from app.services.chunking.models import Chunk
from app.services.intelligence.lexical import exact_lookup
from app.services.intelligence.outlines import save_outline


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--documents", type=int, default=2000)
    parser.add_argument("--chunks-per-document", type=int, default=100)
    parser.add_argument(
        "--output-directory", type=Path, default=Path(".data/evaluation")
    )
    args = parser.parse_args()
    if min(args.documents, args.chunks_per_document) < 1:
        parser.error("Use positive corpus dimensions.")
    args.output_directory.mkdir(exist_ok=True, parents=True)
    run = Path(tempfile.mkdtemp(prefix="passage-scale-", dir=args.output_directory))
    settings.workspace_db_path = str(run / "passages.sqlite")
    WorkspaceRegistry(settings.workspace_db_path)
    workspace = "workspace_passage_scale"
    documents = []
    start = time.perf_counter()
    for document_index in range(args.documents):
        doc_id = f"doc-{document_index:05}"
        generation = f"generation-{document_index:05}"
        docs_record = {
            "document_id": doc_id,
            "filename": f"report-{document_index:05}.txt",
            "index_generation": generation,
            "status": "active",
        }
        documents.append(docs_record)
        chunks = []
        for index in range(args.chunks_per_document):
            text = (
                "The operations report covers inventory and scheduled reviews. "
                f"The result of task KIP-{document_index:05}-{index:03} is approved."
            )
            chunks.append(
                Chunk(
                    id=f"{doc_id}-{index}",
                    document_id=doc_id,
                    index=index,
                    text=text,
                    character_count=len(text),
                    metadata={"page": index + 1},
                )
            )
        save_outline(workspace, doc_id, generation, chunks)
    indexing_seconds = time.perf_counter() - start
    query_times = []
    for index in range(11):
        target = min(args.documents - 1, args.documents * index // 11)
        query_start = time.perf_counter()
        matches = exact_lookup(f"Find KIP-{target:05}-000", workspace, documents, 1)
        query_times.append(1000 * (time.perf_counter() - query_start))
        if (
            len(matches) != 1
            or matches[0].document_id != documents[target]["document_id"]
        ):
            raise RuntimeError(f"Unexpected result for synthetic document {target}.")
    report = {
        "documents": args.documents,
        "passages": args.documents * args.chunks_per_document,
        "indexing_seconds": round(indexing_seconds, 3),
        "sqlite_bytes": sum(
            item.stat().st_size for item in run.glob("passages.sqlite*")
        ),
        "first_query_ms": round(query_times[0], 3),
        "subsequent_queries_median_ms": round(statistics.median(query_times[1:]), 3),
        "queries_verified": len(query_times),
    }
    (run / "results.json").write_text(
        json.dumps(report, indent=2) + "\n", encoding="utf-8"
    )
    print(json.dumps({"report_directory": str(run), **report}, indent=2))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
