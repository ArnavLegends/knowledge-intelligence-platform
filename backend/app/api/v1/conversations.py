"""Workspace-owned conversation history and unified message execution."""

import asyncio
import json
from contextlib import suppress
from threading import Event
from typing import Annotated

from fastapi import APIRouter, Depends, HTTPException, Query, Request, Response
from fastapi.responses import StreamingResponse
from pydantic import BaseModel, Field

from app.core.async_executor import ExecutorOverloadedError, run_blocking
from app.core.config import get_capacity_profile, get_settings
from app.core.exceptions import AppException
from app.core.workspace import get_workspace_id
from app.core.workspace_registry import WorkspaceRegistry, get_workspace_registry
from app.services.agents import AgentOrchestrator, get_agent_orchestrator
from app.services.documents.metadata_store import (
    DocumentMetadataStore,
    get_document_metadata_store,
)
from app.services.intelligence.cancellation import cancellation_scope, check_cancelled
from app.services.intelligence.chat import ChatService, TurnRequest
from app.services.intelligence.conversations import (
    Conversation,
    ConversationStore,
    ConversationSummary,
    Feedback,
    compact,
    turn_index,
    visible_conversation,
)
from app.services.rag.service import RAGService, get_rag_service

router = APIRouter(prefix="/conversations", tags=["conversations"])

Workspace = Annotated[str, Depends(get_workspace_id)]
Registry = Annotated[WorkspaceRegistry, Depends(get_workspace_registry)]
Metadata = Annotated[DocumentMetadataStore, Depends(get_document_metadata_store)]


class Title(BaseModel):
    title: str = Field(default="New conversation", max_length=120)


class Conversations(BaseModel):
    conversations: list[Conversation]


class ConversationPage(BaseModel):
    conversations: list[ConversationSummary]
    next_offset: int | None


class ConversationSearch(BaseModel):
    search: str = Field(max_length=200)


def live_inventory(workspace_id: str, metadata: DocumentMetadataStore) -> dict:
    return {
        doc["document_id"]: doc
        for doc in metadata.list_documents(workspace_id, status="active")
    }


def conversation_page(
    workspace_id: str, registry: WorkspaceRegistry, search: str, limit: int, offset: int
) -> ConversationPage:
    conversations, next_offset = ConversationStore(registry).list_summaries(
        workspace_id, search, limit, offset
    )
    return ConversationPage(conversations=conversations, next_offset=next_offset)


@router.get("")
def list_conversations(
    workspace_id: Workspace,
    registry: Registry,
    metadata: Metadata,
    offset: Annotated[int, Query(ge=0)] = 0,
) -> Conversations:
    active = live_inventory(workspace_id, metadata)
    return Conversations(
        conversations=[
            visible_conversation(conversation, active)
            for conversation in ConversationStore(registry).list(workspace_id, offset)
        ]
    )


@router.get("/summaries")
def list_conversation_summaries(
    workspace_id: Workspace,
    registry: Registry,
    limit: Annotated[int, Query(ge=1, le=50)] = 25,
    offset: Annotated[int, Query(ge=0)] = 0,
) -> ConversationPage:
    return conversation_page(workspace_id, registry, "", limit, offset)


@router.post("/summaries")
def search_conversation_summaries(
    payload: ConversationSearch,
    workspace_id: Workspace,
    registry: Registry,
    limit: Annotated[int, Query(ge=1, le=50)] = 25,
    offset: Annotated[int, Query(ge=0)] = 0,
) -> ConversationPage:
    return conversation_page(workspace_id, registry, payload.search, limit, offset)


@router.post("", status_code=201)
def create_conversation(
    payload: Title, workspace_id: Workspace, registry: Registry
) -> Conversation:
    return ConversationStore(registry).create(workspace_id, payload.title)


@router.get("/{conversation_id}")
def get_conversation(
    conversation_id: str,
    workspace_id: Workspace,
    registry: Registry,
    metadata: Metadata,
) -> Conversation:
    conversation, _ = ConversationStore(registry).get(workspace_id, conversation_id)
    return visible_conversation(conversation, live_inventory(workspace_id, metadata))


@router.patch("/{conversation_id}")
def rename_conversation(
    conversation_id: str,
    payload: Title,
    workspace_id: Workspace,
    registry: Registry,
    metadata: Metadata,
) -> Conversation:
    store = ConversationStore(registry)
    conversation, revision = store.get(workspace_id, conversation_id)
    conversation.title = payload.title.strip() or "New conversation"
    updated = store.update(workspace_id, conversation, revision)
    return visible_conversation(updated, live_inventory(workspace_id, metadata))


@router.delete("/{conversation_id}", status_code=204)
def delete_conversation(
    conversation_id: str, workspace_id: Workspace, registry: Registry
) -> Response:
    ConversationStore(registry).delete(workspace_id, conversation_id)
    return Response(status_code=204)


@router.post("/{conversation_id}/turns", response_model=Conversation)
async def add_turn(
    conversation_id: str,
    payload: TurnRequest,
    request: Request,
    workspace_id: Workspace,
    registry: Registry,
    metadata: Metadata,
    rag: Annotated[RAGService, Depends(get_rag_service)],
    agent: Annotated[AgentOrchestrator, Depends(get_agent_orchestrator)],
) -> Conversation | StreamingResponse:
    store = ConversationStore(registry)
    conversation, revision = store.get(workspace_id, conversation_id)
    index = (
        turn_index(conversation, payload.replace_turn_id)
        if payload.replace_turn_id
        else len(conversation.turns)
    )
    history = conversation.turns[:index]
    chat = ChatService(metadata, rag, agent)
    stop = Event()

    def respond(report=None):
        with cancellation_scope(stop, report):
            check_cancelled()
            return chat.respond(workspace_id, payload, history)

    async def complete(report=None):
        try:
            turn = await run_blocking(
                respond,
                report,
                timeout=get_capacity_profile().max_agent_deadline_seconds + 5,
                max_workers=get_settings().retrieval_executor_workers,
            )
        except ExecutorOverloadedError as exc:
            raise HTTPException(503, "Intelligence is busy. Retry shortly.") from exc
        except TimeoutError as exc:
            raise HTTPException(
                504, "This response exceeded its time limit. Retry or narrow the scope."
            ) from exc
        if stop.is_set():
            raise HTTPException(499, "The client cancelled the response.")
        conversation.turns = [*history, turn]
        conversation.summary = compact(conversation.turns)
        if conversation.title == "New conversation":
            conversation.title = " ".join(turn.question.split())[:85]
        updated = store.update(workspace_id, conversation, revision)
        return visible_conversation(updated, live_inventory(workspace_id, metadata))

    if "text/event-stream" in request.headers.get("accept", ""):

        async def stream():
            def event(name, data):
                return f"event: {name}\ndata: {json.dumps(data)}\n\n"

            loop = asyncio.get_running_loop()
            phases: asyncio.Queue[str | None] = asyncio.Queue()

            def report(phase):
                if not stop.is_set():
                    loop.call_soon_threadsafe(phases.put_nowait, phase)

            task = asyncio.create_task(complete(report))
            task.add_done_callback(lambda _: phases.put_nowait(None))
            try:
                yield event("progress", {"phase": "classifying"})
                while True:
                    try:
                        phase = await asyncio.wait_for(phases.get(), timeout=10)
                    except TimeoutError:
                        yield ": keepalive\n\n"
                        continue
                    if phase is None:
                        break
                    yield event("progress", {"phase": phase})
                result = await task
                yield event("complete", result.model_dump(mode="json"))
            except (AppException, HTTPException) as exc:
                message = exc.message if isinstance(exc, AppException) else exc.detail
                yield event("error", {"status": exc.status_code, "message": message})
            finally:
                stop.set()
                task.cancel()
                with suppress(asyncio.CancelledError, AppException, HTTPException):
                    await task

        return StreamingResponse(
            stream(),
            media_type="text/event-stream",
            headers={"Cache-Control": "no-cache", "X-Accel-Buffering": "no"},
        )

    async def watch_disconnect():
        while (await request.receive())["type"] != "http.disconnect":
            pass
        stop.set()

    monitor = asyncio.create_task(watch_disconnect())
    try:
        return await complete()
    finally:
        stop.set()
        monitor.cancel()
        with suppress(asyncio.CancelledError):
            await monitor


@router.post("/{conversation_id}/turns/{turn_id}/feedback")
def add_feedback(
    conversation_id: str,
    turn_id: str,
    payload: Feedback,
    workspace_id: Workspace,
    registry: Registry,
    metadata: Metadata,
) -> Conversation:
    store = ConversationStore(registry)
    conversation, revision = store.get(workspace_id, conversation_id)
    turn = conversation.turns[turn_index(conversation, turn_id)]
    turn.feedback = payload
    turn.corrective_action = payload.action
    updated = store.update(workspace_id, conversation, revision)
    return visible_conversation(updated, live_inventory(workspace_id, metadata))
