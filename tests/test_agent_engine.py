"""Deterministic and adversarial tests for the bounded agentic engine."""

from __future__ import annotations

import pytest
from fastapi.testclient import TestClient

from app.core.config import Settings, get_settings
from app.core.workspace_registry import WorkspaceRegistry, get_workspace_registry
from app.main import app
from app.services.agents import (
    AgentMode,
    AgentOrchestrator,
    AgentRequest,
    AgentStatus,
    get_agent_orchestrator,
)
from app.services.agents.planner import ActionParseError, parse_action_json
from app.services.agents.policies import AgentBudget, StoppingReason
from app.services.llm.models import LLMRequest, LLMResponse, LLMUsage
from app.services.retrieval.models import RetrievedChunk


class FakeLLMService:
    """Deterministic fake LLM returning scripted responses or raising errors."""

    def __init__(self, responses: list[str | Exception]) -> None:
        self._responses = list(responses)
        self.calls: list[LLMRequest] = []

    def generate(self, request: LLMRequest) -> LLMResponse:
        self.calls.append(request)
        if not self._responses:
            return LLMResponse(
                content='{"tool": "finish", "rationale": "done"}',
                model="fake-model",
                provider="fake",
                usage=LLMUsage(prompt_tokens=10, completion_tokens=5, total_tokens=15),
            )
        item = self._responses.pop(0)
        if isinstance(item, Exception):
            raise item
        return LLMResponse(
            content=item,
            model="fake-model",
            provider="fake",
            usage=LLMUsage(prompt_tokens=20, completion_tokens=10, total_tokens=30),
        )


class FakeMetadataStore:
    """In-memory workspace-scoped document metadata store."""

    def __init__(self, docs_by_ws: dict[str, list[dict]]) -> None:
        self._docs = docs_by_ws

    def list_documents(self, workspace_id: str, status: str = "active") -> list[dict]:
        return [
            d
            for d in self._docs.get(workspace_id, [])
            if d.get("status", "active") == status
        ]


class FakeRetrievalService:
    """Deterministic retrieval service scoped by workspace_id and document_ids."""

    def __init__(self, chunks_by_ws: dict[str, list[RetrievedChunk]]) -> None:
        self._chunks = chunks_by_ws

    def search(self, query) -> list[RetrievedChunk]:
        pool = self._chunks.get(query.workspace_id, [])
        if query.document_id:
            pool = [c for c in pool if c.document_id == query.document_id]
        return pool[: query.top_k]


def _sample_chunks() -> dict[str, list[RetrievedChunk]]:
    return {
        "ws_alpha_1234": [
            RetrievedChunk(
                id="c1",
                document_id="doc_1",
                text="Revenue grew 15% in Q1.",
                score=0.92,
                metadata={"filename": "q1.pdf", "chunk_index": 0},
            ),
            RetrievedChunk(
                id="c2",
                document_id="doc_2",
                text="Costs increased 5% in Q1.",
                score=0.85,
                metadata={"filename": "costs.pdf", "chunk_index": 0},
            ),
        ]
    }


def _sample_meta() -> FakeMetadataStore:
    return FakeMetadataStore(
        {
            "ws_alpha_1234": [
                {"document_id": "doc_1", "filename": "q1.pdf", "chunk_count": 3},
                {"document_id": "doc_2", "filename": "costs.pdf", "chunk_count": 2},
            ],
            "ws_beta_9999": [
                {
                    "document_id": "doc_secret",
                    "filename": "secret.pdf",
                    "chunk_count": 1,
                }
            ],
        }
    )


def test_adaptive_multi_step_retrieval_and_citation_validation():
    """Agent adapts actions based on observations and validates citations."""
    llm = FakeLLMService(
        [
            '{"tool": "list_documents", "rationale": "see available docs"}',
            '{"tool": "search_knowledge", "query": "revenue", "top_k": 2}',
            '{"tool": "search_document", "document_id": "doc_2", '
            '"query": "costs", "top_k": 2}',
            '{"tool": "finish", "rationale": "enough evidence"}',
            "## Executive Summary\n"
            "Revenue grew 15% [E1] while costs rose 5% [E2] [E99].",
        ]
    )
    orch = AgentOrchestrator(
        llm_service=llm,
        retrieval_service=FakeRetrievalService(_sample_chunks()),
        metadata_store=_sample_meta(),
    )
    res = orch.run(
        AgentRequest(task="Compare revenue and costs", mode=AgentMode.AGENTIC_RESEARCH),
        workspace_id="ws_alpha_1234",
    )

    assert res.status == AgentStatus.COMPLETE
    assert res.stopping_reason == StoppingReason.COMPLETED_BY_MODEL.value
    assert res.execution_metrics.tool_calls == 3
    assert res.execution_metrics.retrieval_calls == 2
    assert res.execution_metrics.evidence_count == 2
    assert "[E1]" in res.report
    assert "[E2]" in res.report
    assert "[E99]" not in res.report
    assert "[unsupported-ref: E99]" in res.report
    assert any("E99" in w for w in res.warnings)
    assert "Executive Summary" in res.structured_sections


def test_unauthorized_document_and_duplicate_loop_rejected():
    """Cross-workspace document access is rejected; duplicate actions stop safely."""
    llm = FakeLLMService(
        [
            '{"tool": "search_document", "document_id": "doc_secret", "query": "leak"}',
            '{"tool": "search_knowledge", "query": "revenue", "top_k": 2}',
            '{"tool": "search_knowledge", "query": "revenue", "top_k": 2}',
            "## Executive Summary\nRevenue grew 15% [E1].",
        ]
    )
    orch = AgentOrchestrator(
        llm_service=llm,
        retrieval_service=FakeRetrievalService(_sample_chunks()),
        metadata_store=_sample_meta(),
    )
    res = orch.run(
        AgentRequest(task="Check secret", mode=AgentMode.AGENTIC_RESEARCH),
        workspace_id="ws_alpha_1234",
    )

    assert res.stopping_reason == StoppingReason.DUPLICATE_ACTION_LOOP.value
    assert any("not authorized" in w for w in res.warnings)
    assert res.status == AgentStatus.PARTIAL


def test_malformed_json_repair_and_provider_failure():
    """Malformed JSON triggers 1 bounded repair; provider failure returns FAILED."""
    llm_repair = FakeLLMService(
        [
            "not valid json",
            '{"tool": "search_knowledge", "query": "revenue", "top_k": 1}',
            '{"tool": "finish"}',
            "## Overview\nRevenue grew [E1].",
        ]
    )
    orch = AgentOrchestrator(
        llm_service=llm_repair,
        retrieval_service=FakeRetrievalService(_sample_chunks()),
        metadata_store=_sample_meta(),
    )
    res = orch.run(
        AgentRequest(task="Summarize", mode=AgentMode.DOCUMENT_SUMMARY),
        workspace_id="ws_alpha_1234",
    )
    assert res.status == AgentStatus.COMPLETE

    llm_fail = FakeLLMService([RuntimeError("upstream 503")])
    orch_fail = AgentOrchestrator(
        llm_service=llm_fail,
        retrieval_service=FakeRetrievalService(_sample_chunks()),
        metadata_store=_sample_meta(),
    )
    res_fail = orch_fail.run(
        AgentRequest(task="Summarize", mode=AgentMode.DOCUMENT_SUMMARY),
        workspace_id="ws_alpha_1234",
    )
    assert res_fail.status == AgentStatus.FAILED
    assert res_fail.stopping_reason == StoppingReason.PROVIDER_FAILURE.value


def test_empty_workspace_returns_insufficient_evidence():
    """Empty workspace returns PARTIAL with insufficient_evidence."""
    llm = FakeLLMService(
        [
            '{"tool": "search_knowledge", "query": "anything", "top_k": 2}',
            '{"tool": "finish"}',
        ]
    )
    orch = AgentOrchestrator(
        llm_service=llm,
        retrieval_service=FakeRetrievalService({}),
        metadata_store=FakeMetadataStore({}),
        budget=AgentBudget(max_decision_rounds=3),
    )
    res = orch.run(
        AgentRequest(task="Find anything", mode=AgentMode.EVIDENCE_BRIEF),
        workspace_id="ws_empty_1234",
    )
    assert res.status == AgentStatus.PARTIAL
    assert res.stopping_reason == StoppingReason.INSUFFICIENT_EVIDENCE.value


def test_agents_api_endpoint_auth_and_execution(tmp_path):
    """POST /api/v1/agents/run enforces workspace auth and returns AgentResponse."""
    registry = WorkspaceRegistry(db_path=tmp_path / "workspaces.db")
    meta, token = registry.create_workspace(name="Agent WS")
    ws_id = meta["workspace_id"]

    settings = Settings(
        workspace_auth_enforce=True,
        admin_api_key="admin-key",
        data_dir=str(tmp_path),
    )
    llm = FakeLLMService(
        [
            '{"tool": "finish"}',
        ]
    )
    orch = AgentOrchestrator(
        llm_service=llm,
        retrieval_service=FakeRetrievalService({}),
        metadata_store=FakeMetadataStore({}),
    )

    app.dependency_overrides[get_settings] = lambda: settings
    app.dependency_overrides[get_workspace_registry] = lambda: registry
    app.dependency_overrides[get_agent_orchestrator] = lambda: orch
    try:
        with TestClient(app) as client:
            # Missing auth -> 401
            r_unauth = client.post(
                "/api/v1/agents/run",
                json={"task": "Test task", "mode": "agentic_research"},
                headers={"X-KIP-Workspace-ID": ws_id},
            )
            assert r_unauth.status_code == 401

            # Valid auth -> 200
            r_ok = client.post(
                "/api/v1/agents/run",
                json={"task": "Test task", "mode": "agentic_research"},
                headers={
                    "X-KIP-Workspace-ID": ws_id,
                    "X-KIP-Workspace-Token": token,
                },
            )
            assert r_ok.status_code == 200
            body = r_ok.json()
            assert body["mode"] == "agentic_research"
            assert body["status"] == "partial"
            assert body["stopping_reason"] == "insufficient_evidence"
    finally:
        app.dependency_overrides.clear()


@pytest.mark.parametrize(
    "bad_json",
    [
        '{"tool": "execute_python", "code": "import os"}',
        '{"tool": "search_knowledge", "query": "ok", "workspace_id": "ws_evil"}',
        '{"tool": "search_knowledge", "query": "' + ("x" * 600) + '"}',
        '{"tool": "search_knowledge", "query": "ok", "top_k": 99}',
        "not json at all",
    ],
)
def test_adversarial_action_payloads_rejected(bad_json: str):
    """Unknown tools, extra fields, oversized queries, and invalid args are rejected."""
    with pytest.raises(ActionParseError):
        parse_action_json(bad_json)


def test_unsupported_report_without_citations_marked_partial():
    """A report with zero valid citations when evidence exists is marked PARTIAL."""
    llm = FakeLLMService(
        [
            '{"tool": "search_knowledge", "query": "revenue", "top_k": 1}',
            '{"tool": "finish"}',
            "## Executive Summary\nRevenue grew 15% with no citations.",
        ]
    )
    orch = AgentOrchestrator(
        llm_service=llm,
        retrieval_service=FakeRetrievalService(_sample_chunks()),
        metadata_store=_sample_meta(),
    )
    res = orch.run(
        AgentRequest(task="Check revenue", mode=AgentMode.AGENTIC_RESEARCH),
        workspace_id="ws_alpha_1234",
    )
    assert res.status == AgentStatus.PARTIAL
    assert any("no valid evidence citations" in w for w in res.warnings)
