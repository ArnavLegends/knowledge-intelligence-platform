"""Durable workspace-scoped conversations and feedback."""

import builtins
import json
import uuid
from datetime import UTC, datetime
from typing import Literal

from pydantic import BaseModel, Field

from app.core.exceptions import AppException, NotFoundError
from app.core.workspace_registry import WorkspaceRegistry
from app.services.analytics.models import AnalyticsResult
from app.services.intelligence.execution import ExecutionRecord, generation
from app.services.intelligence.history_sources import redact_archived_sources
from app.services.rag.models import ContextItem


def now() -> str:
    return datetime.now(UTC).isoformat()


class Feedback(BaseModel):
    category: Literal[
        "helpful",
        "not_helpful",
        "incorrect_answer",
        "missing_documents",
        "incorrect_citation",
        "incomplete_analysis",
        "calculation_concern",
        "other",
    ]
    comment: str = Field(default="", max_length=1200)

    @property
    def action(self) -> str | None:
        return {
            "incorrect_answer": "Recheck the evidence.",
            "incorrect_citation": "Recheck the cited passages.",
            "missing_documents": "Expand coverage to the remaining documents.",
            "incomplete_analysis": "Continue with a deeper analysis.",
            "calculation_concern": "Recalculate using the same dataset and filters.",
        }.get(self.category)


class Turn(BaseModel):
    turn_id: str = Field(default_factory=lambda: uuid.uuid4().hex)
    created_at: str = Field(default_factory=now)
    question: str
    answer: str
    sources: list[ContextItem] = Field(default_factory=list)
    historical_source_notices: list[str] = Field(default_factory=list)
    reconciled_document_ids: list[str] | None = None
    execution: ExecutionRecord
    calculations: list[AnalyticsResult] = Field(default_factory=list)
    feedback: Feedback | None = None
    corrective_action: str | None = None


class Conversation(BaseModel):
    conversation_id: str = Field(default_factory=lambda: uuid.uuid4().hex)
    title: str = "New conversation"
    created_at: str = Field(default_factory=now)
    updated_at: str = Field(default_factory=now)
    turns: list[Turn] = Field(default_factory=list)
    summary: str = ""


class ConversationSummary(BaseModel):
    conversation_id: str
    title: str
    updated_at: str


def live_sources(turn: Turn, active: dict) -> list[ContextItem]:
    return [
        source
        for source in turn.sources
        if _source_state(turn, source, active) == "current"
    ]


def _source_state(turn: Turn, source: ContextItem, active: dict) -> str:
    doc_id = source.document_id
    if doc_id not in active or source.metadata.get("history_excerpt_removed"):
        return "unavailable"
    saved_generation = turn.execution.document_generations.get(doc_id)
    if not saved_generation:
        return "unverified"
    if saved_generation != generation(active[doc_id]):
        return "superseded"
    return "current"


def visible_conversation(conversation: Conversation, active: dict) -> Conversation:
    turns = []
    for turn in conversation.turns:
        current = []
        notices = list(turn.historical_source_notices)
        for source in turn.sources:
            state = _source_state(turn, source, active)
            if state == "current":
                current.append(source)
            else:
                label = source.metadata.get("citation", f"Source {source.rank}")
                filename = source.filename or "Document"
                notices.append(f"{label} · {filename} · {state}")
        turns.append(
            turn.model_copy(
                update={
                    "sources": current,
                    "historical_source_notices": list(dict.fromkeys(notices)),
                }
            )
        )
    return conversation.model_copy(update={"turns": turns})


class ConversationStore:
    """Use the workspace registry's database and per-tenant ownership."""

    def __init__(self, registry: WorkspaceRegistry) -> None:
        self._registry = registry

    def list(self, workspace_id: str, offset: int = 0) -> list[Conversation]:
        with self._registry.conversation_connection() as conn:
            rows = conn.execute(
                "SELECT payload FROM conversations WHERE workspace_id=? "
                "ORDER BY updated_at DESC, conversation_id LIMIT 50 OFFSET ?",
                (workspace_id, offset),
            ).fetchall()
        return [Conversation.model_validate_json(row["payload"]) for row in rows]

    def list_summaries(
        self, workspace_id: str, search: str, limit: int, offset: int
    ) -> tuple[builtins.list[ConversationSummary], int | None]:
        query = search.strip().casefold()
        with self._registry.conversation_connection() as conn:
            conn.create_function(
                "casefold", 1, lambda text: (text or "").casefold(), deterministic=True
            )
            rows = conn.execute(
                """SELECT conversation_id, updated_at,
                          json_extract(payload, '$.title') AS title
                   FROM conversations
                   WHERE workspace_id = :workspace
                     AND (
                         :query = ''
                         OR instr(
                             casefold(json_extract(payload, '$.title')), :query
                         ) > 0
                         OR EXISTS (
                             SELECT 1
                             FROM json_each(conversations.payload, '$.turns') AS turn
                             WHERE instr(
                                 casefold(json_extract(turn.value, '$.question')),
                                 :query
                             ) > 0 OR instr(
                                 casefold(json_extract(turn.value, '$.answer')), :query
                             ) > 0
                         )
                     )
                   ORDER BY updated_at DESC, conversation_id ASC
                   LIMIT :limit OFFSET :offset""",
                {
                    "workspace": workspace_id,
                    "query": query,
                    "limit": limit + 1,
                    "offset": offset,
                },
            ).fetchall()
        next_offset = offset + limit if len(rows) > limit else None
        return [ConversationSummary(**dict(row)) for row in rows[:limit]], next_offset

    def get(self, workspace_id: str, conversation_id: str) -> tuple[Conversation, int]:
        with self._registry.conversation_connection() as conn:
            row = conn.execute(
                "SELECT payload, revision FROM conversations "
                "WHERE workspace_id=? AND conversation_id=?",
                (workspace_id, conversation_id),
            ).fetchone()
            if row is None:
                legacy = conn.execute(
                    "SELECT payload, updated_at FROM workspace_history "
                    "WHERE workspace_id=? AND entry_id=? AND kind='chat'",
                    (workspace_id, conversation_id),
                ).fetchone()
                if legacy is None:
                    raise NotFoundError("Conversation not found.")
                conversation = self._legacy_conversation(conversation_id, legacy)
                conn.execute(
                    "INSERT OR IGNORE INTO conversations VALUES (?, ?, ?, ?, 0)",
                    (
                        workspace_id,
                        conversation_id,
                        conversation.updated_at,
                        conversation.model_dump_json(),
                    ),
                )
                conn.execute(
                    "DELETE FROM workspace_history "
                    "WHERE workspace_id=? AND entry_id=? AND kind='chat'",
                    (workspace_id, conversation_id),
                )
                row = conn.execute(
                    "SELECT payload, revision FROM conversations "
                    "WHERE workspace_id=? AND conversation_id=?",
                    (workspace_id, conversation_id),
                ).fetchone()
        return Conversation.model_validate_json(row["payload"]), row["revision"]

    @staticmethod
    def _legacy_conversation(conversation_id: str, row) -> Conversation:
        payload = json.loads(row["payload"])
        saved_at = row["updated_at"]
        turns = []
        for item in payload.get("turns", []):
            if not isinstance(item, dict) or not isinstance(item.get("result"), dict):
                continue
            question, answer = item.get("question"), item["result"].get("answer")
            if isinstance(question, str) and isinstance(answer, str):
                turns.append(
                    Turn(
                        question=question,
                        answer=answer,
                        created_at=saved_at,
                        execution=ExecutionRecord(
                            intent="legacy",
                            strategy="legacy_history",
                            status="partial",
                            limitations=[
                                "This older answer has no verifiable execution record."
                            ],
                        ),
                        historical_source_notices=[
                            "Historical sources are unavailable for verification."
                        ],
                    )
                )
        title = " ".join(turns[0].question.split())[:85] if turns else "Conversation"
        return Conversation(
            conversation_id=conversation_id,
            title=title,
            created_at=saved_at,
            updated_at=saved_at,
            turns=turns,
        )

    def create(self, workspace_id: str, title: str) -> Conversation:
        conversation = Conversation(title=title.strip() or "New conversation")
        with self._registry.conversation_connection() as conn:
            conn.execute(
                "INSERT INTO conversations VALUES (?, ?, ?, ?, 0)",
                (
                    workspace_id,
                    conversation.conversation_id,
                    conversation.updated_at,
                    conversation.model_dump_json(),
                ),
            )
        return conversation

    def update(
        self, workspace_id: str, conversation: Conversation, revision: int
    ) -> Conversation:
        conversation.updated_at = now()
        payload = conversation.model_dump(mode="json")
        with self._registry.conversation_connection() as conn:
            conn.execute("BEGIN IMMEDIATE")
            redact_archived_sources(conn, workspace_id, payload)
            changed = conn.execute(
                "UPDATE conversations SET payload=?, updated_at=?, revision=revision+1 "
                "WHERE workspace_id=? AND conversation_id=? AND revision=?",
                (
                    json.dumps(payload),
                    conversation.updated_at,
                    workspace_id,
                    conversation.conversation_id,
                    revision,
                ),
            ).rowcount
        if not changed:
            raise AppException(
                "The conversation changed during this request. Reload it to continue.",
                code="conversation_changed",
                status_code=409,
            )
        return conversation

    def delete(self, workspace_id: str, conversation_id: str) -> None:
        with self._registry.conversation_connection() as conn:
            changed = conn.execute(
                "DELETE FROM conversations WHERE workspace_id=? AND conversation_id=?",
                (workspace_id, conversation_id),
            ).rowcount
        if not changed:
            raise NotFoundError("Conversation not found.")


def turn_index(conversation: Conversation, turn_id: str) -> int:
    for index, turn in enumerate(conversation.turns):
        if turn.turn_id == turn_id:
            return index
    raise NotFoundError("Conversation turn not found.")


def compact(turns: list[Turn]) -> str:
    older = turns[:-4]
    return "\n".join(
        f"{turn.question[:170]} "
        f"[scope: {', '.join(turn.execution.selected_document_ids[:4])}]"
        for turn in older[-12:]
    )[:2400]
