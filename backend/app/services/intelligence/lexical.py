"""Exact evidence for identifiers and quoted terms in indexed excerpts."""

import re

from app.services.intelligence.outlines import load_outlines
from app.services.intelligence.passages import search_passages
from app.services.retrieval.models import RetrievedChunk

_EXACT = re.compile(r'"([^"\n]{3,160})"|\b([A-Za-z]{2,12}[-_]\d[\w-]{1,40})\b')


def exact_lookup(
    question: str, workspace_id: str, documents: list[dict], top_k: int
) -> list[RetrievedChunk]:
    terms = [first or second for first, second in _EXACT.findall(question)][:4]
    if not terms:
        return []
    patterns = [
        re.compile(r"(?<!\w)" + re.escape(term) + r"(?!\w)", re.I) for term in terms
    ]
    matches = []
    matched_documents = set()
    for passage in search_passages(workspace_id, documents, terms, max(50, top_k * 12)):
        if passage.document_id in matched_documents:
            continue
        if all(pattern.search(passage.text or "") for pattern in patterns):
            matches.append(passage)
            matched_documents.add(passage.document_id)
            if len(matches) == top_k:
                return matches

    older_documents = [
        doc for doc in documents[:200] if doc["document_id"] not in matched_documents
    ]
    snippets = load_outlines(workspace_id, older_documents)
    for doc in older_documents:
        outline = snippets.get(doc["document_id"])
        if not outline:
            continue
        for excerpt in outline["excerpts"]:
            if all(pattern.search(excerpt["text"]) for pattern in patterns):
                matches.append(
                    RetrievedChunk(
                        id=excerpt["id"],
                        document_id=doc["document_id"],
                        text=excerpt["text"],
                        metadata={
                            **excerpt["metadata"],
                            "workspace_id": workspace_id,
                            "filename": doc["filename"],
                            "match": "exact",
                        },
                    )
                )
                break
        if len(matches) == top_k:
            break
    return matches
