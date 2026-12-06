"""Independent deterministic evaluation harness for KIP v2.0 agentic workflows."""

from __future__ import annotations

import json
from pathlib import Path

from app.services.agents import AgentMode, AgentOrchestrator, AgentRequest, AgentStatus
from app.services.llm.models import LLMRequest, LLMResponse, LLMUsage
from app.services.retrieval.models import RetrievedChunk


class _ScriptedLLM:
    def __init__(self, responses: list[str]) -> None:
        self._responses = list(responses)

    def generate(self, request: LLMRequest) -> LLMResponse:
        text = self._responses.pop(0) if self._responses else '{"tool": "finish"}'
        return LLMResponse(
            content=text,
            model="scripted-eval",
            provider="eval",
            usage=LLMUsage(prompt_tokens=50, completion_tokens=20, total_tokens=70),
        )


class _EvalMeta:
    def __init__(self, docs: list[dict]) -> None:
        self._docs = docs

    def list_documents(self, workspace_id: str, status: str = "active") -> list[dict]:
        return self._docs if workspace_id == "eval_ws_001" else []


class _EvalRetrieval:
    def __init__(self, chunks: list[RetrievedChunk]) -> None:
        self._chunks = chunks

    def search(self, query) -> list[RetrievedChunk]:
        pool = self._chunks
        if query.document_id:
            pool = [c for c in pool if c.document_id == query.document_id]
        return pool[: query.top_k]


def run_evaluation() -> dict:
    docs = [
        {"document_id": "d1", "filename": "alpha_2025.txt", "chunk_count": 1},
        {"document_id": "d2", "filename": "beta_2025.txt", "chunk_count": 1},
    ]
    chunks = [
        RetrievedChunk(
            id="c1",
            document_id="d1",
            text="Project Alpha launched in March 2025 with 99.2% uptime.",
            score=0.91,
            metadata={"filename": "alpha_2025.txt", "chunk_index": 0},
        ),
        RetrievedChunk(
            id="c2",
            document_id="d2",
            text="Audit Beta reported Project Alpha uptime was 94.1% in March 2025.",
            score=0.88,
            metadata={"filename": "beta_2025.txt", "chunk_index": 0},
        ),
    ]

    cases = [
        (
            "multi_doc_comparison",
            AgentMode.MULTI_DOC_COMPARISON,
            "Compare Project Alpha uptime across reports.",
            [
                '{"tool": "search_knowledge", "query": "Project Alpha uptime", "top_k": 2}',
                '{"tool": "finish"}',
                "## Comparison Overview\nAlpha report states 99.2% [E1], Beta states 94.1% [E2].",
            ],
            AgentStatus.COMPLETE,
        ),
        (
            "contradiction_analysis",
            AgentMode.CONTRADICTION_ANALYSIS,
            "Identify conflicting uptime claims.",
            [
                '{"tool": "search_knowledge", "query": "uptime", "top_k": 2}',
                '{"tool": "finish"}',
                "## Claim A and Evidence\n99.2% [E1]\n## Claim B and Evidence\n94.1% [E2]",
            ],
            AgentStatus.COMPLETE,
        ),
        (
            "insufficient_evidence",
            AgentMode.AGENTIC_RESEARCH,
            "What is the 2030 budget?",
            ['{"tool": "finish"}'],
            AgentStatus.PARTIAL,
        ),
    ]

    results = []
    for name, mode, task, scripted, expected_status in cases:
        orch = AgentOrchestrator(
            llm_service=_ScriptedLLM(scripted),
            retrieval_service=_EvalRetrieval(
                chunks if name != "insufficient_evidence" else []
            ),
            metadata_store=_EvalMeta(docs if name != "insufficient_evidence" else []),
        )
        res = orch.run(AgentRequest(task=task, mode=mode), workspace_id="eval_ws_001")
        results.append(
            {
                "case": name,
                "passed": res.status == expected_status,
                "status": res.status.value,
                "stopping_reason": res.stopping_reason,
                "evidence_count": res.execution_metrics.evidence_count,
                "duration_ms": res.execution_metrics.duration_ms,
            }
        )

    summary = {
        "evaluation_type": "deterministic_mechanical",
        "total_cases": len(results),
        "passed_cases": sum(1 for r in results if r["passed"]),
        "results": results,
    }
    return summary


if __name__ == "__main__":
    out = run_evaluation()
    print(json.dumps(out, indent=2))
    Path("evaluation/agent_v2_eval_results.json").write_text(
        json.dumps(out, indent=2), encoding="utf-8"
    )
