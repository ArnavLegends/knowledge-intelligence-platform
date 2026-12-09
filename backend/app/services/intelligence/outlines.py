"""Generation-specific structural excerpts for bounded corpus analysis."""

import json
import re
import sqlite3
from collections import Counter
from contextlib import closing
from typing import Any

from app.core.config import settings
from app.services.chunking.models import Chunk
from app.services.intelligence.passages import location, write_passages
from app.services.retrieval.models import RetrievedChunk

_WORDS = re.compile(r"[^\W\d_][\w-]{3,}", re.UNICODE)
_STOP = set(
    [
        "about",
        "after",
        "among",
        "before",
        "being",
        "could",
        "from",
        "have",
        "into",
        "only",
        "other",
        "over",
        "should",
        "some",
        "than",
        "that",
        "their",
        "them",
        "then",
        "there",
        "these",
        "they",
        "this",
        "through",
        "very",
        "were",
        "what",
        "when",
        "where",
        "which",
        "while",
        "will",
        "with",
        "would",
        "your",
    ]
)
_ENTITY = re.compile(r"\b(?:[A-Z]{2,12}[-_]\d[\w-]*|[A-Z]{2,8})\b")
_CLAIM = re.compile(
    r"\b(?:must|shall|requires?|found|reported|concludes?|recommends?)\b|\d+%"
)


def _representation(chunks: list[Chunk]) -> dict:
    terms: Counter[str] = Counter()
    entities: Counter[str] = Counter()
    sections = []
    width = (len(chunks) + 11) // 12
    for start in range(0, len(chunks), width):
        end = min(len(chunks), start + width)
        section_terms: Counter[str] = Counter()
        for chunk in chunks[start:end]:
            for token in _WORDS.findall(chunk.text.lower()):
                if token in _STOP:
                    continue
                if token in terms or len(terms) < 8192:
                    terms[token] += 1
                if token in section_terms or len(section_terms) < 1024:
                    section_terms[token] += 1
            for entity in _ENTITY.findall(chunk.text):
                if entity in entities or len(entities) < 256:
                    entities[entity] += 1
        section_topics = [term for term, _ in section_terms.most_common(6)]
        candidates = range(start, end)
        representative = max(
            candidates,
            key=lambda position: sum(
                topic in chunks[position].text.lower() for topic in section_topics
            ),
        )
        sample = chunks[representative]
        claims = [
            value[:300]
            for value in re.split(r"(?<=[.!?])\s+|\n+", sample.text)
            if len(value) >= 12 and _CLAIM.search(value.casefold())
        ][:2]
        sections.append(
            {
                "start": start,
                "end": end,
                "topics": section_topics,
                "claim_candidates": claims,
                "excerpt": {
                    "id": sample.id,
                    "text": sample.text[:580],
                    "metadata": {**location(sample), "chunk_index": representative},
                },
            }
        )
    return {
        "sampled": len(sections),
        "total_chunks": len(chunks),
        "topics": [term for term, _ in terms.most_common(12)],
        "entities": [entity for entity, _ in entities.most_common(16)],
        "sections": sections,
        "excerpts": [section["excerpt"] for section in sections],
    }


def save_outline(
    workspace_id: str,
    document_id: str,
    index_generation: str,
    chunks: list[Chunk],
    *,
    db_path: str | None = None,
) -> bool:
    if not index_generation or not chunks:
        return False
    outline = _representation(chunks)
    try:
        with (
            closing(
                sqlite3.connect(db_path or settings.workspace_db_path, timeout=1)
            ) as conn,
            conn,
        ):
            conn.execute("BEGIN IMMEDIATE")
            inventory_exists = conn.execute(
                "SELECT 1 FROM sqlite_master WHERE name='documents' AND type='table'"
            ).fetchone()
            if inventory_exists:
                current = conn.execute(
                    "SELECT 1 FROM documents WHERE workspace_id=? AND document_id=? "
                    "AND index_generation=? AND status='active'",
                    (workspace_id, document_id, index_generation),
                ).fetchone()
                if not current:
                    return False
            conn.execute(
                "CREATE TABLE IF NOT EXISTS document_outlines ("
                "workspace_id TEXT NOT NULL, document_id TEXT NOT NULL, "
                "generation TEXT NOT NULL, payload TEXT NOT NULL, "
                "PRIMARY KEY (workspace_id, document_id, generation))"
            )
            conn.execute(
                "INSERT OR REPLACE INTO document_outlines VALUES (?, ?, ?, ?)",
                (workspace_id, document_id, index_generation, json.dumps(outline)),
            )
            conn.execute(
                "DELETE FROM document_outlines WHERE workspace_id=? AND document_id=? "
                "AND generation<>?",
                (workspace_id, document_id, index_generation),
            )
            conn.execute("SAVEPOINT lexical_passages")
            try:
                write_passages(
                    conn, workspace_id, document_id, index_generation, chunks
                )
            except sqlite3.Error:
                conn.execute("ROLLBACK TO lexical_passages")
                return False
            finally:
                conn.execute("RELEASE lexical_passages")
    except sqlite3.Error:
        return False
    return True


def delete_outline(
    workspace_id: str, document_id: str, *, db_path: str | None = None
) -> None:
    try:
        with (
            closing(
                sqlite3.connect(db_path or settings.workspace_db_path, timeout=1)
            ) as conn,
            conn,
        ):
            if conn.execute(
                "SELECT 1 FROM sqlite_master WHERE name='document_outlines'"
            ).fetchone():
                conn.execute(
                    "DELETE FROM document_outlines "
                    "WHERE workspace_id=? AND document_id=?",
                    (workspace_id, document_id),
                )
            if conn.execute(
                "SELECT 1 FROM sqlite_master WHERE name='document_passages'"
            ).fetchone():
                conn.execute(
                    "DELETE FROM document_passages "
                    "WHERE workspace_id=? AND document_id=?",
                    (workspace_id, document_id),
                )
    except sqlite3.Error as exc:
        from app.core.exceptions import AppException

        raise AppException(
            "Passage removal is incomplete. Retry deleting the document.",
            code="document_cleanup_pending",
            status_code=503,
        ) from exc


def load_outlines(
    workspace_id: str, documents: list[dict[str, Any]]
) -> dict[str, dict]:
    generations = {
        doc["document_id"]: doc.get("index_generation")
        for doc in documents
        if doc.get("index_generation") and doc.get("status") == "active"
    }
    if not generations:
        return {}
    result = {}
    try:
        with closing(sqlite3.connect(settings.workspace_db_path, timeout=1)) as conn:
            keys = list(generations)
            for offset in range(0, len(keys), 250):
                batch = keys[offset : offset + 250]
                placeholders = ",".join("?" for _ in batch)
                rows = conn.execute(
                    "SELECT document_id, generation, payload FROM document_outlines "
                    f"WHERE workspace_id=? AND document_id IN ({placeholders})",
                    (workspace_id, *batch),
                )
                for doc_id, generation, content in rows:
                    if generation == generations[doc_id]:
                        result[doc_id] = json.loads(content)
    except (sqlite3.Error, ValueError):
        return {}
    return result


def outline_evidence(
    document_id: str,
    outline: dict,
    query: str,
    number: int,
) -> list[RetrievedChunk]:
    terms = {token.casefold() for token in _WORDS.findall(query)} - _STOP
    excerpts = sorted(
        outline["excerpts"],
        key=lambda excerpt: (
            -len(
                terms.intersection(
                    token.casefold() for token in _WORDS.findall(excerpt["text"])
                )
            )
        ),
    )[:number]
    return [
        RetrievedChunk(
            id=excerpt["id"],
            document_id=document_id,
            text=excerpt["text"],
            metadata={
                **excerpt["metadata"],
                "excerpts_sampled": outline["sampled"],
                "document_chunks": outline["total_chunks"],
            },
        )
        for excerpt in excerpts
    ]
