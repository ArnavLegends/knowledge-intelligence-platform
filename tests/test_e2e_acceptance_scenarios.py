"""End-to-end acceptance scenario tests for KIP v2.0."""

from __future__ import annotations

import json

from app.services.agents import AgentMode, AgentOrchestrator, AgentRequest
from app.services.documents.storage import LocalDocumentStorage
from app.services.llm.models import LLMRequest, LLMResponse, LLMUsage
from app.services.retrieval.models import RetrievedChunk


class _ScenarioLLM:
    def __init__(self, responses: list[str]) -> None:
        self._responses = list(responses)

    def generate(self, request: LLMRequest) -> LLMResponse:
        text = self._responses.pop(0) if self._responses else '{"tool": "finish"}'
        return LLMResponse(
            content=text,
            model="scenario-model",
            provider="scenario",
            usage=LLMUsage(prompt_tokens=30, completion_tokens=15, total_tokens=45),
        )


class _ScenarioMeta:
    def __init__(self, docs_by_ws: dict[str, list[dict]]) -> None:
        self._docs = docs_by_ws

    def list_documents(self, workspace_id: str, status: str = "active") -> list[dict]:
        return self._docs.get(workspace_id, [])


class _ScenarioRetrieval:
    def search(self, query) -> list[RetrievedChunk]:
        return []


def test_scenario_4_spreadsheet_intelligence_through_agent(tmp_path):
    """Scenario 4: Agent invokes inspect_dataset & aggregate_data on CSV."""
    storage = LocalDocumentStorage(base_dir=tmp_path / "docs")
    ws_id = "ws_scenario4"
    doc_id = "doc_q_rev"
    csv_bytes = b"Quarter,Revenue\nQ1,12\nQ2,15\nQ3,18\nQ4,21\n"
    storage.save_file(ws_id, doc_id, "quarterly_revenue.csv", csv_bytes)

    meta = _ScenarioMeta(
        {
            ws_id: [
                {
                    "document_id": doc_id,
                    "filename": "quarterly_revenue.csv",
                    "chunk_count": 1,
                }
            ]
        }
    )
    llm = _ScenarioLLM(
        [
            json.dumps({"tool": "inspect_dataset", "document_id": doc_id}),
            json.dumps(
                {
                    "tool": "aggregate_data",
                    "document_id": doc_id,
                    "column": "Revenue",
                    "op": "sum",
                }
            ),
            json.dumps(
                {
                    "tool": "aggregate_data",
                    "document_id": doc_id,
                    "column": "Revenue",
                    "op": "mean",
                }
            ),
            json.dumps({"tool": "finish"}),
            "## Executive Summary\nTotal revenue is 66 and mean is 16.5.",
        ]
    )

    orch = AgentOrchestrator(
        llm_service=llm,
        retrieval_service=_ScenarioRetrieval(),
        metadata_store=meta,
        document_storage=storage,
    )
    res = orch.run(
        AgentRequest(
            task="Calculate total and mean quarterly revenue.",
            mode=AgentMode.AGENTIC_RESEARCH,
        ),
        workspace_id=ws_id,
    )

    assert res.status.value == "complete"
    assert res.execution_metrics.tool_calls == 3
    events = [e.event for e in res.trace]
    assert "tool_completed" in events
    assert len(res.blocks) >= 3
    metric_values = [b.value for b in res.blocks if b.type == "metric"]
    assert "66.0" in metric_values
    assert "16.5" in metric_values


def test_scenario_10_cross_workspace_analytics_rejected(tmp_path):
    """Scenario 10: Workspace A cannot run analytics on Workspace B's dataset."""
    storage = LocalDocumentStorage(base_dir=tmp_path / "docs")
    storage.save_file("ws_beta", "doc_secret", "secret.csv", b"a,b\n1,2\n")

    meta = _ScenarioMeta(
        {"ws_beta": [{"document_id": "doc_secret", "filename": "secret.csv"}]}
    )
    llm = _ScenarioLLM(
        [
            json.dumps({"tool": "inspect_dataset", "document_id": "doc_secret"}),
            json.dumps({"tool": "finish"}),
        ]
    )
    orch = AgentOrchestrator(
        llm_service=llm,
        retrieval_service=_ScenarioRetrieval(),
        metadata_store=meta,
        document_storage=storage,
    )
    res = orch.run(
        AgentRequest(task="Inspect secret.csv", mode=AgentMode.AGENTIC_RESEARCH),
        workspace_id="ws_alpha",
    )
    assert any("not authorized" in w for w in res.warnings)
