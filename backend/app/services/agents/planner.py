"""Provider-neutral structured action selection with strict JSON validation."""

from __future__ import annotations

import json
import re

from pydantic import TypeAdapter, ValidationError

from app.services.agents.models import AgentAction, AgentMode
from app.services.agents.prompts import PLANNER_SYSTEM_PROMPT
from app.services.llm.models import LLMMessage, LLMRequest, LLMResponse
from app.services.llm.service import LLMService

_ACTION_ADAPTER: TypeAdapter[AgentAction] = TypeAdapter(AgentAction)
_JSON_FENCE_RE = re.compile(r"```(?:json)?\s*(\{.*?\})\s*```", re.DOTALL)


class ActionParseError(Exception):
    """Raised when model output cannot be parsed into a valid AgentAction."""


def parse_action_json(raw_text: str) -> AgentAction:
    """Parse and validate raw model output against the AgentAction union."""
    text = raw_text.strip()
    match = _JSON_FENCE_RE.search(text)
    if match:
        text = match.group(1).strip()

    try:
        data = json.loads(text)
    except json.JSONDecodeError as exc:
        raise ActionParseError(f"Malformed JSON action: {exc}") from exc

    if not isinstance(data, dict):
        raise ActionParseError("Action payload must be a JSON object.")

    try:
        return _ACTION_ADAPTER.validate_python(data)
    except ValidationError as exc:
        raise ActionParseError(
            f"Invalid action schema: {exc.errors()[0]['msg']}"
        ) from exc


class AgentPlanner:
    """Selects the next bounded tool action using the configured LLMService."""

    def __init__(self, llm_service: LLMService) -> None:
        self._llm = llm_service

    def select_action(
        self,
        task: str,
        mode: AgentMode,
        observations: list[str],
        evidence_count: int,
        remaining_retrievals: int,
        max_tokens: int = 300,
    ) -> tuple[AgentAction, LLMResponse]:
        """Request the next structured action from the LLM."""
        obs_text = (
            "\n\n".join(
                f"Observation {i + 1}:\n{o}" for i, o in enumerate(observations)
            )
            if observations
            else "No tool observations yet."
        )
        user_prompt = (
            f"Workflow Mode: {mode.value}\n"
            f"Task: {task}\n"
            f"Evidence collected so far: {evidence_count}\n"
            f"Remaining retrieval budget: {remaining_retrievals}\n\n"
            f"{obs_text}\n\n"
            "Select the next single JSON action."
        )
        resp = self._llm.generate(
            LLMRequest(
                messages=[
                    LLMMessage(role="system", content=PLANNER_SYSTEM_PROMPT),
                    LLMMessage(role="user", content=user_prompt),
                ],
                temperature=0.0,
                max_output_tokens=max_tokens,
            )
        )
        try:
            action = parse_action_json(resp.content)
        except ActionParseError as exc:
            exc.raw_output = resp.content
            raise
        return action, resp

    def repair_action(
        self,
        bad_output: str,
        error_msg: str,
        max_tokens: int = 300,
    ) -> tuple[AgentAction, LLMResponse]:
        """Attempt a single bounded repair of malformed action JSON."""
        resp = self._llm.generate(
            LLMRequest(
                messages=[
                    LLMMessage(role="system", content=PLANNER_SYSTEM_PROMPT),
                    LLMMessage(
                        role="user",
                        content=(
                            f"Your previous output was invalid: {error_msg}\n"
                            f"Previous output: {bad_output[:300]}\n"
                            "Return ONLY one valid JSON action object."
                        ),
                    ),
                ],
                temperature=0.0,
                max_output_tokens=max_tokens,
            )
        )
        action = parse_action_json(resp.content)
        return action, resp
