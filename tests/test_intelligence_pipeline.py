"""Deterministic evaluation of routing, persistence, coverage and quota recovery."""

import re
import time
from pathlib import Path
from types import SimpleNamespace

import pytest

from app.core.config import Settings, settings
from app.core.exceptions import AppException, EmbeddingRateLimitError, NotFoundError
from app.core.workspace_registry import WorkspaceRegistry
from app.services.agents.models import AgentMode, AgentRequest
from app.services.agents.orchestrator import AgentOrchestrator
from app.services.chunking.models import Chunk
from app.services.documents.metadata_store import DocumentMetadataStore
from app.services.embeddings.manager import EmbeddingManager
from app.services.embeddings.models import Embedding, EmbeddingInput, EmbeddingRequest
from app.services.intelligence.chat import ChatService, TurnRequest
from app.services.intelligence.conversations import ConversationStore
from app.services.intelligence.execution import coverage
from app.services.intelligence.intent import Intent, classify
from app.services.intelligence.lexical import exact_lookup
from app.services.intelligence.outlines import save_outline
from app.services.intelligence.passages import neighboring_passages, search_passages
from app.services.llm.models import LLMResponse
from app.services.rag.models import ContextItem, RAGRequest, RAGResponse
from app.services.rag.service import RAGService
from app.services.retrieval.models import RetrievedChunk


def inventory(count):
    return [
        {
            "document_id": f"doc_{index}",
            "filename": f"report_{index}.txt",
            "status": "active",
            "index_generation": f"generation_{index}",
        }
        for index in range(count)
    ]


class CorpusModel:
    def generate(self, request):
        prompt = request.messages[-1].content
        evidence = re.findall(r"^\[(E\d+)\] \(doc=(.*?), doc_id=", prompt, re.MULTILINE)
        return LLMResponse(
            content="\n".join(f"{name} [{citation}]" for citation, name in evidence),
            model="fixture",
            provider="fixture",
        )


class ScopedRetrieval:
    def search(self, request):
        return [
            RetrievedChunk(
                id=f"{request.document_id}-1",
                document_id=request.document_id,
                text="The policy sets a ten day limit.",
                metadata={"workspace_id": request.workspace_id},
            )
        ]


@pytest.mark.parametrize(
    ("question", "intent"),
    [
        (
            "which is the most interesting document u could find "
            "amongst all of them? and why",
            Intent.QUALITY,
        ),
        (
            "which is ur worst and least intresting document and why? "
            "rate it and tell why in 2 lines only",
            Intent.QUALITY,
        ),
        (
            "most and least intresting file according to u in only 2 lines.. "
            "give stars as rating",
            Intent.QUALITY,
        ),
        ("explain why that is ur most intresting document", Intent.TRANSFORM),
        ("why did you only consider two documents?", Intent.EXECUTION),
        ("What does each document talk about?", Intent.CORPUS),
        ("Which one is least useful for my project?", Intent.QUALITY),
        ("Give me the top three files and why.", Intent.QUALITY),
        ("Why is that your choice?", Intent.TRANSFORM),
        ("Why did you search only two files?", Intent.EXECUTION),
        ("Explain that in only two lines.", Intent.TRANSFORM),
        ("Which documents were missing?", Intent.EXECUTION),
        ("Which one stands out across the entire library?", Intent.QUALITY),
        ("Which would you recommend out of everything uploaded?", Intent.QUALITY),
        ("Rank these.", Intent.QUALITY),
        ("Compare those.", Intent.COMPARISON),
        ("Which report has the highest quality among all of them?", Intent.QUALITY),
        ("Which was the weakest file? Just give the answer.", Intent.QUALITY),
    ],
)
def test_natural_chat_routing(question, intent):
    assert classify(question, has_previous=True).kind == intent


class RankingModel(CorpusModel):
    def generate(self, request):
        prompt = request.messages[-1].content
        if "shared criteria" in prompt:
            evidence = re.findall(
                r"^\[(E\d+)\] \(doc=(.*?), doc_id=", prompt, re.MULTILINE
            )
            top = evidence[-1]
            last = evidence[0]
            return LLMResponse(
                content=(
                    f"Most: {top[1]} ★★★★★ — concrete experiments "
                    f"[ {top[0].lower()} ].\n\n"
                    f"Least: {last[1]} ★☆☆☆☆ — narrow scope [{last[0]}]."
                ),
                model="fixture",
                provider="fixture",
            )
        if "Earlier answer:" in prompt:
            return LLMResponse(
                content=prompt.split("Earlier answer:\n", 1)[1],
                model="fixture",
                provider="fixture",
            )
        if "Context Information:" in prompt:
            return LLMResponse(
                content="The document describes a research topic. [Source 1]",
                model="fixture",
                provider="fixture",
            )
        return super().generate(request)


def test_chat_assessment_uses_current_inventory_and_references(tmp_path, monkeypatch):
    db = str(tmp_path / "knowledge.sqlite")
    monkeypatch.setattr(settings, "workspace_db_path", db)
    ws = "workspace_intelligence"
    metadata = DocumentMetadataStore(db)
    store = ConversationStore(WorkspaceRegistry(db))
    conversation = store.create(ws, "Assessment")
    captions = {}

    def publish(index, generation):
        doc_id = f"document_{index}"
        name = f"report_{index}.txt"
        text = f"Research topic {index}. Material from {generation}."
        metadata.record_document(
            doc_id,
            ws,
            name,
            generation,
            "text/plain",
            len(text),
            index_generation=generation,
        )
        save_outline(
            ws,
            doc_id,
            generation,
            [
                Chunk(
                    id=generation,
                    index=0,
                    document_id=doc_id,
                    text=text,
                    character_count=len(text),
                )
            ],
        )
        captions[doc_id] = (generation, text)

    class CurrentRetrieval:
        def search(self, request):
            if request.document_id is not None:
                doc_ids = [request.document_id]
            else:
                doc_ids = request.filters["document_id"] if request.filters else []
            return [
                RetrievedChunk(
                    id=captions[doc_id][0],
                    document_id=doc_id,
                    text=captions[doc_id][1],
                    metadata={"workspace_id": ws},
                )
                for doc_id in doc_ids
            ]

    model = RankingModel()
    retrieval = CurrentRetrieval()
    chat = ChatService(
        metadata,
        RAGService(retrieval, model, metadata_store=metadata),
        AgentOrchestrator(model, retrieval, metadata_store=metadata),
    )
    for index in range(1, 7):
        publish(index, f"generation-{index}")

    def ask(question, ids=None):
        current, revision = store.get(ws, conversation.conversation_id)
        turn = chat.respond(
            ws, TurnRequest(message=question, document_ids=ids), current.turns
        )
        current.turns.append(turn)
        store.update(ws, current, revision)
        return turn

    question = (
        "most and least intresting file according to u in only 2 lines.. "
        "give stars as rating"
    )
    first = ask(question)
    assert first.execution.strategy == "corpus_assessment"
    assert first.execution.status == "complete"
    assert len(first.execution.represented_document_ids) == 6
    assert len(first.execution.cited_document_ids) == 2
    assert len(first.answer.splitlines()) == 2
    assert "★★★★★" in first.answer
    assert len(first.sources) == 2
    chosen, other = (source.document_id for source in first.sources)
    unrelated = next(doc_id for doc_id in captions if doc_id not in {chosen, other})
    metadata.delete_document(unrelated, ws)
    diagnostic = ask("Why did you search only two files?")
    assert diagnostic.execution.historical_execution_id == first.execution.execution_id
    assert len(diagnostic.execution.represented_document_ids) == 6
    follow_up = ask("Why is that your choice?")
    assert follow_up.execution.strategy == "prior_answer_transformation"
    assert follow_up.execution.reused_document_ids

    index = int(chosen.rsplit("_", 1)[1])
    publish(index, "current-replacement")
    current = ask("What does that document say now?")
    assert current.execution.selected_document_ids == [chosen]
    assert any("current-replacement" in source.text for source in current.sources)
    publish(7, "new-upload")
    ranking = ask(question)
    assert "document_7" in ranking.execution.represented_document_ids
    assert unrelated not in ranking.execution.selected_document_ids
    explicit = ask(question, [unrelated, "document_7"])
    assert explicit.execution.selected_document_ids == ["document_7"]
    assert explicit.execution.reconciled_document_count == 1
    empty = ask(question, [unrelated])
    assert not empty.execution.selected_document_ids
    assert empty.execution.status == "partial"
    metadata.delete_document(ranking.sources[0].document_id, ws)
    deleted_id = ranking.sources[0].document_id
    historic = ask("What evidence supports the previous answer?")
    assert all(
        source.document_id != ranking.sources[0].document_id
        for source in historic.sources
    )
    reopened, _ = ConversationStore(WorkspaceRegistry(db)).get(
        ws, conversation.conversation_id
    )
    assert reopened.conversation_id == conversation.conversation_id
    assert any(
        source.document_id == deleted_id and source.text == ""
        for turn in reopened.turns
        for source in turn.sources
    )
    with pytest.raises(NotFoundError):
        store.get("other_workspace", conversation.conversation_id)


def test_legacy_chat_migrates_in_place_without_unverified_excerpts(tmp_path):
    registry = WorkspaceRegistry(str(tmp_path / "legacy.sqlite"))
    ws = "workspace_intelligence"
    registry.save_history(
        ws,
        "legacy-chat",
        "chat",
        {
            "turns": [
                {
                    "question": "What was recorded?",
                    "result": {
                        "answer": "The earlier answer. [Source 1]",
                        "sources": [{"document_id": "unknown", "text": "old excerpt"}],
                    },
                }
            ]
        },
    )
    store = ConversationStore(registry)
    with pytest.raises(NotFoundError):
        store.get("other_workspace", "legacy-chat")
    restored, revision = store.get(ws, "legacy-chat")
    assert restored.conversation_id == "legacy-chat"
    assert restored.turns[0].answer == "The earlier answer. [Source 1]"
    assert restored.turns[0].execution.strategy == "legacy_history"
    assert not restored.turns[0].sources
    assert restored == store.get(ws, "legacy-chat")[0]
    assert revision == 0


def test_factual_search_separates_candidates_from_evidence(tmp_path):
    docs = inventory(6)
    metadata = SimpleNamespace(
        list_documents=lambda *args, **kwargs: docs,
        get_active_document_ids=lambda workspace_id: {
            doc["document_id"] for doc in docs
        },
    )

    class OnePassage:
        def search(self, request):
            assert request.top_k > 5
            return [RetrievedChunk(id="1", document_id="doc_0", text="A 7-day policy.")]

    class CitationModel:
        def generate(self, request):
            return LLMResponse(
                content="Seven days. [ source 1 ]", model="fixture", provider="fixture"
            )

    rag = RAGService(OnePassage(), CitationModel(), metadata_store=metadata)
    result = rag.answer(
        RAGRequest(query="What is the policy?", profile="deep", adaptive_retrieval=True)
    )
    assert len(result.execution.candidate_document_ids) == 6
    assert not result.execution.examined_document_ids
    assert result.execution.retrieved_document_ids == ["doc_0"]
    assert result.execution.cited_document_ids == ["doc_0"]
    assert result.answer == "Seven days. [Source 1]"


@pytest.mark.parametrize("count", [6, 20, 48])
def test_document_coverage_and_continuation(tmp_path, monkeypatch, count):
    monkeypatch.setattr(settings, "workspace_db_path", str(tmp_path / "outline.sqlite"))
    ws = "workspace_intelligence"
    docs = inventory(count)
    metadata = SimpleNamespace(list_documents=lambda *args, **kwargs: docs)
    engine = AgentOrchestrator(
        llm_service=CorpusModel(),
        retrieval_service=ScopedRetrieval(),
        metadata_store=metadata,
    )
    request = AgentRequest(
        mode=AgentMode.DOCUMENT_SUMMARY,
        task="Summarize every document",
    )
    start = time.perf_counter()
    before = engine.run(request, ws)
    before_ms = (time.perf_counter() - start) * 1000
    assert before.execution
    for doc in docs:
        chunk = Chunk(
            id=doc["document_id"] + "-1",
            index=0,
            document_id=doc["document_id"],
            text="Tracking code ABC-204. Teams report metrics monthly.",
            character_count=52,
            metadata={"page": 1},
        )
        save_outline(ws, doc["document_id"], doc["index_generation"], [chunk])

    start = time.perf_counter()
    after = engine.run(request, ws)
    after_ms = (time.perf_counter() - start) * 1000
    assert after.execution
    assert len(after.execution.available_document_ids) == count
    assert len(after.execution.cited_document_ids) == min(count, 20)
    assert len(after.execution.uncovered_documents) == max(0, count - 20)
    assert after.execution_metrics.retrieval_calls == 0
    assert (
        before.execution_metrics.retrieval_calls
        > after.execution_metrics.retrieval_calls
    )
    relation = engine.run(
        AgentRequest(mode=AgentMode.MULTI_DOC_COMPARISON, task="Compare these reports"),
        ws,
    )
    assert len(relation.execution.represented_document_ids) == min(count, 20)
    assert len(exact_lookup("What is ABC-204?", ws, docs, 3)) == 3
    assert exact_lookup("What is ABC-204?", "other_workspace", docs, 3) == []
    print(
        f"corpus={count} old_cited={len(before.execution.cited_document_ids)} "
        f"new_cited={len(after.execution.cited_document_ids)} "
        f"old_searches={before.execution_metrics.retrieval_calls} new_searches=0 "
        f"old_ms={before_ms:.2f} new_ms={after_ms:.2f}"
    )
    if count > 20:
        chat = ChatService(metadata, None, engine)
        turn = chat.respond(ws, TurnRequest(message=request.task), [])
        continuation = chat.respond(
            ws, TurnRequest(message="Continue with the remaining documents"), [turn]
        )
        first = set(turn.execution.cited_document_ids)
        following = set(continuation.execution.cited_document_ids)
        assert first.isdisjoint(following)
        assert len(first | following) == 40


def test_chat_history_explanation_transformation_and_workspace_isolation(tmp_path):
    ws = "workspace_intelligence"
    docs = inventory(20)
    metadata = SimpleNamespace(list_documents=lambda *args, **kwargs: docs)
    seen = []
    sources = [
        ContextItem(
            chunk_id=f"{index}", document_id=f"doc_{index}", text="Fact", rank=index + 1
        )
        for index in range(2)
    ]

    def answer(request):
        seen.append(request)
        return RAGResponse(
            answer="The policy has two provisions. [Source 1] [Source 2]",
            sources=sources,
            execution=coverage(
                intent="factual",
                strategy="fixture",
                documents=docs,
                selected=request.document_ids or [doc["document_id"] for doc in docs],
                attempted=["doc_0", "doc_1"],
                retrieved=["doc_0", "doc_1"],
                represented=["doc_0", "doc_1"],
                cited=["doc_0", "doc_1"],
            ),
        )

    chat = ChatService(
        metadata,
        SimpleNamespace(
            answer=answer, revise=lambda *args: ("Two rules. [Source 1]", sources)
        ),
        None,
    )
    db = str(tmp_path / "conversations.sqlite")
    store = ConversationStore(WorkspaceRegistry(db))
    conversation = store.create(ws, "Policy")
    first = chat.respond(ws, TurnRequest(message="What does the policy require?"), [])
    clarification = chat.respond(
        ws, TurnRequest(message="Why did you only consider two documents?"), [first]
    )
    assert "20 available documents" in clarification.answer
    assert "cited 2" in clarification.answer
    simplified = chat.respond(
        ws, TurnRequest(message="Make the previous answer shorter."), [first]
    )
    assert simplified.answer.startswith("Two rules.")
    assert len(seen) == 1
    follow_up = chat.respond(
        ws, TurnRequest(message="What about the second document?"), [first]
    )
    assert follow_up.execution.selected_document_ids == ["doc_1"]
    assert seen[-1].synthesis_question == "What about the second document?"
    assert "What does the policy require?" in seen[-1].query
    conversation.turns = [first, clarification, simplified, follow_up]
    store.update(ws, conversation, 0)
    restored, revision = ConversationStore(WorkspaceRegistry(db)).get(
        ws, conversation.conversation_id
    )
    assert restored.turns == conversation.turns
    assert revision == 1
    with pytest.raises(AppException, match="changed during"):
        store.update(ws, conversation, 0)
    with pytest.raises(NotFoundError):
        store.get("other_workspace", conversation.conversation_id)
    docs[0]["index_generation"] = "replacement"
    blocked = chat.respond(
        ws, TurnRequest(message="Make the previous answer shorter."), [first]
    )
    assert not blocked.sources
    assert blocked.execution.status == "partial"
    assert classify("What is today's weather?").kind == Intent.EXTERNAL


def test_embedding_checkpoint_restart_and_cross_workspace_cache_isolation(
    tmp_path: Path,
    monkeypatch,
):
    now = [1000.0]
    monkeypatch.setattr(
        "app.services.embeddings.quota.time", SimpleNamespace(time=lambda: now[0])
    )
    settings = Settings(
        workspace_db_path=str(tmp_path / "checkpoints.sqlite"),
        embedding_batch_max_inputs=1,
    )

    class Provider:
        name = "fixture"

        def __init__(self, fail_at=None):
            self.calls = []
            self.fail_at = fail_at

        def embed(self, request):
            self.calls.extend(item.text for item in request.inputs)
            if len(self.calls) == self.fail_at:
                raise EmbeddingRateLimitError(retry_after_seconds=5)
            return [
                Embedding(
                    source_id=item.source_id,
                    vector=[1.0, 0.0],
                    dimensions=2,
                    metadata=item.metadata,
                )
                for item in request.inputs
            ]

    request = EmbeddingRequest(
        workspace_id="embeddings_a",
        purpose="document",
        inputs=[
            EmbeddingInput(source_id="1", text="Chunk A"),
            EmbeddingInput(source_id="2", text="Chunk B"),
            EmbeddingInput(source_id="3", text="Chunk A"),
        ],
    )
    limited = Provider(fail_at=2)
    with pytest.raises(EmbeddingRateLimitError):
        EmbeddingManager(settings=settings, provider=limited).embed(request)
    restarted = Provider()
    manager = EmbeddingManager(settings=settings, provider=restarted)
    with pytest.raises(EmbeddingRateLimitError, match="rate limit"):
        manager.embed(request)
    assert not restarted.calls
    now[0] += 5
    recovered = manager.embed(request)
    assert restarted.calls == ["Chunk B"]
    assert [item.source_id for item in recovered] == ["1", "2", "3"]
    separated = Provider()
    manager = EmbeddingManager(settings=settings, provider=separated)
    manager.embed(request.model_copy(update={"workspace_id": "embeddings_b"}))
    assert separated.calls == ["Chunk A", "Chunk B"]


def test_conversations_progress_stream_and_local_feedback(tmp_path):
    from fastapi import FastAPI, Header
    from fastapi.testclient import TestClient

    from app.api.v1.conversations import router
    from app.core.exceptions import register_exception_handlers
    from app.core.workspace import get_workspace_id
    from app.core.workspace_registry import get_workspace_registry
    from app.services.agents.orchestrator import get_agent_orchestrator
    from app.services.documents.metadata_store import get_document_metadata_store
    from app.services.rag.service import get_rag_service

    store = WorkspaceRegistry(str(tmp_path / "chat_api.sqlite"))
    app = FastAPI()
    app.include_router(router)
    register_exception_handlers(app)

    def workspace(tenant: str = Header(default="workspace_a")) -> str:
        return tenant

    app.dependency_overrides.update(
        {
            get_workspace_id: workspace,
            get_workspace_registry: lambda: store,
            get_document_metadata_store: lambda: SimpleNamespace(
                list_documents=lambda *args, **kwargs: []
            ),
            get_rag_service: lambda: None,
            get_agent_orchestrator: lambda: None,
        }
    )
    with TestClient(app) as client:
        response = client.post("/conversations", json={})
        assert response.status_code == 201
        url = f"/conversations/{response.json()['conversation_id']}"
        regular = client.post(url + "/turns", json={"message": "Hello"})
        assert regular.status_code == 200
        stream = client.post(
            url + "/turns",
            json={"message": "Thanks"},
            headers={"Accept": "text/event-stream"},
        )
        assert stream.status_code == 200
        assert "event: progress" in stream.text
        assert "event: complete" in stream.text
        turns = client.get(url).json()["turns"]
        assert len(turns) == 2
        feedback = client.post(
            f"{url}/turns/{turns[0]['turn_id']}/feedback",
            json={"category": "missing_documents", "comment": "Check remaining files."},
        )
        assert feedback.json()["turns"][0]["corrective_action"]
        assert client.get(url, headers={"tenant": "workspace_b"}).status_code == 404


def test_full_text_passages_are_generation_and_workspace_scoped(tmp_path, monkeypatch):
    monkeypatch.setattr(
        settings, "workspace_db_path", str(tmp_path / "passages.sqlite")
    )
    doc = inventory(1)[0]
    workspace = "workspace_indexed"
    chunks = [
        Chunk(
            id=f"passage_{index}",
            document_id=doc["document_id"],
            index=index,
            text="The operative limit for XA-449 is 23 days."
            if index == 13
            else "Background.",
            character_count=64,
            metadata={"page": index + 1},
        )
        for index in range(28)
    ]
    save_outline(workspace, doc["document_id"], doc["index_generation"], chunks)
    found = search_passages(workspace, [doc], ["XA-449"], 10)
    assert [(chunk.id, chunk.metadata["page"]) for chunk in found] == [
        ("passage_13", 14)
    ]
    assert exact_lookup("Explain XA-449", workspace, [doc], 3)[0].id == "passage_13"
    neighbors = neighboring_passages(workspace, doc, ["passage_13"])
    assert [chunk.id for chunk in neighbors] == ["passage_12", "passage_14"]
    assert search_passages("unrelated_workspace", [doc], ["XA-449"], 10) == []
    newer = {**doc, "index_generation": "gen_second"}
    save_outline(workspace, doc["document_id"], newer["index_generation"], chunks[:2])
    assert search_passages(workspace, [doc, newer], ["XA-449"], 10) == []
    assert neighboring_passages(workspace, doc, ["passage_13"]) == []


def test_execution_explains_explicit_scope_exclusions():
    docs = inventory(3)
    record = coverage(
        intent="factual",
        strategy="fixture",
        documents=docs,
        selected=["doc_1"],
        attempted=["doc_1"],
        retrieved=["doc_1"],
        represented=["doc_1"],
        cited=["doc_1"],
    )
    assert record.workspace_ready_document_ids == ["doc_0", "doc_1", "doc_2"]
    assert record.ready_document_ids == ["doc_1"]
    assert [doc.document_id for doc in record.excluded_documents] == ["doc_0", "doc_2"]
    assert "report_0.txt — Outside the selected scope." in record.explain()


def test_provider_limit_turn_preserves_failure_without_claiming_any_evidence():
    docs = inventory(4)

    def limited(_):
        raise EmbeddingRateLimitError(retry_after_seconds=45, daily=True)

    chat = ChatService(
        SimpleNamespace(list_documents=lambda *args, **kwargs: docs),
        SimpleNamespace(answer=limited),
        None,
    )
    turn = chat.respond(
        "workspace_fixture", TurnRequest(message="What does the policy say?"), []
    )
    assert turn.execution.status == "failed"
    assert turn.execution.provider_status == {"request": "provider_daily_quota"}
    assert len(turn.execution.selected_document_ids) == 4
    assert not turn.execution.retrieved_document_ids
    assert not turn.sources
    assert classify("How many documents do I have?").kind == Intent.INVENTORY
    assert classify("How many pages are in the policy document?").kind == Intent.FACTUAL
