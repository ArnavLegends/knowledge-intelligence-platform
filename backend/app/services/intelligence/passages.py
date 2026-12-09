"""Workspace and generation filtered full-text passage storage."""

import json
import sqlite3
from contextlib import closing

from app.core.config import settings
from app.services.chunking.models import Chunk
from app.services.retrieval.models import RetrievedChunk

LOCATORS = {
    "page",
    "sheet",
    "slide",
    "row",
    "section",
    "json_path",
    "heading",
    "segment",
    "source_type",
    "locator",
}


def location(chunk: Chunk) -> dict[str, str | int]:
    return {
        key: value
        for key, value in chunk.metadata.items()
        if key in LOCATORS and isinstance(value, (str, int))
    }


def initialize_passages(conn: sqlite3.Connection) -> None:
    for statement in (
        """CREATE TABLE IF NOT EXISTS document_passages (
            row_id INTEGER PRIMARY KEY, workspace_id TEXT NOT NULL,
            document_id TEXT NOT NULL, generation TEXT NOT NULL,
            position INTEGER NOT NULL, chunk_id TEXT NOT NULL,
            text TEXT NOT NULL, location TEXT NOT NULL
        )""",
        """CREATE INDEX IF NOT EXISTS idx_passage_scope
            ON document_passages (workspace_id, document_id, generation, position)""",
        """CREATE VIRTUAL TABLE IF NOT EXISTS passage_terms USING fts5(
            text, content='document_passages', content_rowid='row_id'
        )""",
        """CREATE TRIGGER IF NOT EXISTS insert_passage_terms
            AFTER INSERT ON document_passages BEGIN
                INSERT INTO passage_terms(rowid, text) VALUES (new.row_id, new.text);
            END""",
        """CREATE TRIGGER IF NOT EXISTS delete_passage_terms
            AFTER DELETE ON document_passages BEGIN
                INSERT INTO passage_terms(passage_terms, rowid, text)
                    VALUES ('delete', old.row_id, old.text);
            END""",
    ):
        conn.execute(statement)


def write_passages(
    conn: sqlite3.Connection,
    workspace: str,
    document_id: str,
    generation: str,
    chunks: list[Chunk],
) -> None:
    initialize_passages(conn)
    conn.execute(
        "DELETE FROM document_passages WHERE workspace_id=? AND document_id=?",
        (workspace, document_id),
    )
    conn.executemany(
        "INSERT INTO document_passages "
        "(workspace_id,document_id,generation,position,chunk_id,text,location) "
        "VALUES (?, ?, ?, ?, ?, ?, ?)",
        (
            (
                workspace,
                document_id,
                generation,
                position,
                chunk.id,
                chunk.text,
                json.dumps(location(chunk)),
            )
            for position, chunk in enumerate(chunks)
        ),
    )


def _as_chunk(
    row: sqlite3.Row, workspace: str, filename: str, match: str
) -> RetrievedChunk:
    return RetrievedChunk(
        id=row["chunk_id"],
        document_id=row["document_id"],
        text=row["text"],
        metadata={
            **json.loads(row["location"]),
            "workspace_id": workspace,
            "filename": filename,
            "chunk_index": row["position"],
            "match": match,
        },
    )


def search_passages(
    workspace: str,
    documents: list[dict],
    phrases: list[str],
    limit: int,
    *,
    db_path: str | None = None,
) -> list[RetrievedChunk]:
    scoped = {
        doc["index_generation"]: doc for doc in documents if doc.get("index_generation")
    }
    if not scoped or not phrases:
        return []
    expression = " AND ".join(
        '"' + phrase.replace('"', '""') + '"' for phrase in phrases
    )
    result = []
    try:
        with closing(
            sqlite3.connect(db_path or settings.workspace_db_path, timeout=1)
        ) as conn:
            conn.row_factory = sqlite3.Row
            generations = list(scoped)
            for offset in range(0, len(generations), 250):
                batch = generations[offset : offset + 250]
                placeholders = ",".join("?" for _ in batch)
                rows = conn.execute(
                    "SELECT p.*, bm25(passage_terms) AS rank FROM passage_terms "
                    "JOIN document_passages p ON p.row_id=passage_terms.rowid "
                    "WHERE passage_terms MATCH ? AND p.workspace_id=? "
                    f"AND p.generation IN ({placeholders}) ORDER BY rank LIMIT ?",
                    (expression, workspace, *batch, limit),
                )
                for row in rows:
                    doc = scoped[row["generation"]]
                    if doc["document_id"] == row["document_id"]:
                        result.append(
                            (
                                row["rank"],
                                _as_chunk(row, workspace, doc["filename"], "exact"),
                            )
                        )
    except (sqlite3.Error, ValueError):
        return []
    result.sort(key=lambda item: item[0])
    return [chunk for _, chunk in result[:limit]]


def neighboring_passages(
    workspace: str,
    document: dict,
    chunk_ids: list[str],
) -> list[RetrievedChunk]:
    generation = document.get("index_generation")
    if not generation or not chunk_ids:
        return []
    ids = [item.removeprefix(f"{generation}_") for item in chunk_ids[:8]]
    placeholders = ",".join("?" for _ in ids)
    try:
        with closing(sqlite3.connect(settings.workspace_db_path, timeout=1)) as conn:
            conn.row_factory = sqlite3.Row
            rows = conn.execute(
                "SELECT DISTINCT neighbor.* FROM document_passages p "
                "JOIN document_passages neighbor "
                "ON neighbor.workspace_id=p.workspace_id "
                "AND neighbor.document_id=p.document_id "
                "AND neighbor.generation=p.generation "
                "AND neighbor.position IN (p.position-1,p.position+1) "
                "WHERE p.workspace_id=? AND p.document_id=? AND p.generation=? "
                f"AND p.chunk_id IN ({placeholders}) "
                "ORDER BY neighbor.position LIMIT 4",
                (workspace, document["document_id"], generation, *ids),
            )
            return [
                _as_chunk(row, workspace, document["filename"], "adjacent")
                for row in rows
            ]
    except (sqlite3.Error, ValueError):
        return []
