"""Budgets, stopping policies, and duplicate-action detection."""

from __future__ import annotations

import json
from dataclasses import dataclass
from enum import StrEnum

from app.services.agents.models import AgentAction


class StoppingReason(StrEnum):
    """Machine-readable reasons for terminating an agent run."""

    COMPLETED_BY_MODEL = "completed_by_model"
    DECISION_BUDGET_EXHAUSTED = "decision_budget_exhausted"
    RETRIEVAL_BUDGET_EXHAUSTED = "retrieval_budget_exhausted"
    LLM_CALL_BUDGET_EXHAUSTED = "llm_call_budget_exhausted"
    DEADLINE_EXCEEDED = "deadline_exceeded"
    DUPLICATE_ACTION_LOOP = "duplicate_action_loop"
    INSUFFICIENT_EVIDENCE = "insufficient_evidence"
    PROVIDER_FAILURE = "provider_failure"
    INVALID_ACTION_LIMIT = "invalid_action_limit"


@dataclass(frozen=True)
class AgentBudget:
    """Conservative, deterministic execution budget defaults."""

    max_decision_rounds: int = 4
    max_retrieval_ops: int = 3
    max_llm_calls: int = 5
    max_deadline_seconds: float = 45.0
    max_evidence_items: int = 20
    max_top_k: int = 5
    max_task_length: int = 2000
    max_observation_chars: int = 4000
    max_context_chars: int = 12000
    max_output_tokens: int = 1500

    def __post_init__(self) -> None:
        if self.max_llm_calls < 2:
            raise ValueError("max_llm_calls must be >= 2 to reserve synthesis.")
        if self.max_decision_rounds < 1:
            raise ValueError("max_decision_rounds must be >= 1.")


def normalize_action_signature(action: AgentAction) -> str:
    """Produce a canonical signature for duplicate-action detection."""
    payload = action.model_dump(exclude={"rationale"})
    if "query" in payload and isinstance(payload["query"], str):
        payload["query"] = " ".join(payload["query"].lower().split())
    return json.dumps(payload, sort_keys=True)
