"""Remove source excerpts from retained workspace history after document deletion."""

import json
import sqlite3


def _items(value):
    return value if isinstance(value, list) else []


def source_items(payload: dict):
    for turn in _items(payload.get("turns")):
        if isinstance(turn, dict):
            result = turn.get("result", turn)
            if isinstance(result, dict):
                for source in _items(result.get("sources")):
                    if isinstance(source, dict):
                        yield source
    if isinstance(result := payload.get("result"), dict):
        for source in _items(result.get("evidence")):
            if isinstance(source, dict):
                yield source


def redact_source_items(payload: dict, removed: set[str]) -> bool:
    changed = False
    for source in source_items(payload):
        doc_id = source.get("document_id")
        if not isinstance(doc_id, str) or doc_id not in removed:
            continue
        for field in ("text", "content"):
            if field in source:
                source[field] = ""
        metadata = source.get("metadata")
        if not isinstance(metadata, dict):
            metadata = {}
            source["metadata"] = metadata
        metadata["history_excerpt_removed"] = True
        changed = True
    return changed


def scrub_deleted_source(
    conn: sqlite3.Connection, workspace_id: str, document_id: str
) -> None:
    """Use the caller's lifecycle transaction to invalidate in-flight revisions."""
    existing = {
        row[0]
        for row in conn.execute(
            "SELECT name FROM sqlite_master WHERE type='table' "
            "AND name IN ('conversations', 'workspace_history')"
        )
    }
    for table, id_column, revision in (
        ("conversations", "conversation_id", ", revision=revision+1"),
        ("workspace_history", "entry_id", ""),
    ):
        if table not in existing:
            continue
        rows = conn.execute(
            f"SELECT {id_column}, payload FROM {table} "
            "WHERE workspace_id=? AND instr(payload, ?) > 0",
            (workspace_id, document_id),
        ).fetchall()
        for entry_id, raw in rows:
            payload = json.loads(raw)
            if isinstance(payload, dict) and redact_source_items(
                payload, {document_id}
            ):
                conn.execute(
                    f"UPDATE {table} SET payload=?{revision} "
                    f"WHERE workspace_id=? AND {id_column}=?",
                    (json.dumps(payload), workspace_id, entry_id),
                )


def redact_archived_sources(
    conn: sqlite3.Connection, workspace_id: str, payload: dict
) -> None:
    document_ids = {
        source["document_id"]
        for source in source_items(payload)
        if isinstance(source.get("document_id"), str)
    }
    if (
        not document_ids
        or not conn.execute(
            "SELECT 1 FROM sqlite_master WHERE type='table' AND name='documents'"
        ).fetchone()
    ):
        return
    unavailable = {
        row[0]
        for row in conn.execute(
            "SELECT document_id FROM documents WHERE workspace_id=? "
            "AND status IN ('deleted', 'deleting')",
            (workspace_id,),
        )
    }
    if unavailable & document_ids:
        redact_source_items(payload, unavailable)
