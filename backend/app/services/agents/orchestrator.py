"""Central bounded state machine orchestrator for KIP v2.0."""

from __future__ import annotations

import re
import time
import uuid

from app.core.config import get_capacity_profile
from app.services.agents.evidence import EvidenceLedger, estimate_tokens
from app.services.agents.models import (
    AgentRequest,
    AgentResponse,
    AgentState,
    AgentStatus,
    ExecutionMetrics,
    ExecutionProfile,
    FinishAction,
    SearchDocumentAction,
    SearchKnowledgeAction,
)
from app.services.agents.planner import ActionParseError, AgentPlanner
from app.services.agents.policies import (
    AgentBudget,
    StoppingReason,
    normalize_action_signature,
)
from app.services.agents.prompts import build_synthesis_prompt
from app.services.agents.tools import AgentToolRegistry, ToolAuthorizationError
from app.services.agents.tracing import TraceCollector
from app.services.documents.metadata_store import (
    DocumentMetadataStore,
    get_document_metadata_store,
)
from app.services.documents.storage import LocalDocumentStorage, get_document_storage
from app.services.llm.models import LLMMessage, LLMRequest, LLMResponse
from app.services.llm.service import LLMService, get_llm_service
from app.services.retrieval.service import RetrievalService, get_retrieval_service

_SECTION_RE = re.compile(r"^##\s+(.+)$", re.MULTILINE)


def _extract_sections(markdown_text: str) -> dict[str, str]:
    """Extract markdown ## sections into a dictionary."""
    matches = list(_SECTION_RE.finditer(markdown_text))
    if not matches:
        return {}
    sections: dict[str, str] = {}
    for idx, match in enumerate(matches):
        title = match.group(1).strip()
        start = match.end()
        end = matches[idx + 1].start() if idx + 1 < len(matches) else len(markdown_text)
        sections[title] = markdown_text[start:end].strip()
    return sections


class AgentOrchestrator:
    """Bounded single-agent orchestrator with explicit state transitions."""

    def __init__(
        self,
        llm_service: LLMService | None = None,
        retrieval_service: RetrievalService | None = None,
        metadata_store: DocumentMetadataStore | None = None,
        document_storage: LocalDocumentStorage | None = None,
        budget: AgentBudget | None = None,
    ) -> None:
        self._llm = llm_service or get_llm_service()
        self._retrieval = retrieval_service or get_retrieval_service()
        self._metadata = metadata_store or get_document_metadata_store()
        self._storage = document_storage or get_document_storage()
        self._budget = budget or AgentBudget()
        self._planner = AgentPlanner(self._llm)

    def run(self, request: AgentRequest, workspace_id: str) -> AgentResponse:
        """Execute a bounded agentic workflow for an authenticated workspace."""
        run_id = f"run_{uuid.uuid4().hex[:12]}"
        t_start = time.perf_counter()
        deadline = t_start + self._budget.max_deadline_seconds

        cap = get_capacity_profile()
        profile = request.profile
        if profile == ExecutionProfile.QUICK:
            profile_rounds = 1
        elif profile == ExecutionProfile.DEEP_RESEARCH:
            profile_rounds = cap.max_agent_rounds
        else:
            profile_rounds = min(self._budget.max_decision_rounds, cap.max_agent_rounds)

        max_rounds = min(request.max_steps or profile_rounds, profile_rounds)
        estimated_input_tokens = 0

        ledger = EvidenceLedger(
            max_items=self._budget.max_evidence_items,
            max_context_chars=self._budget.max_context_chars,
        )
        tools = AgentToolRegistry(
            workspace_id=workspace_id,
            retrieval_service=self._retrieval,
            metadata_store=self._metadata,
            ledger=ledger,
            permitted_document_ids=request.document_ids,
            max_observation_chars=self._budget.max_observation_chars,
            document_storage=self._storage,
        )
        tracer = TraceCollector()

        observations: list[str] = []
        seen_signatures: set[str] = set()
        warnings: list[str] = []

        model_calls = 0
        retrieval_calls = 0
        tool_calls = 0
        prompt_tokens = 0
        completion_tokens = 0
        total_tokens = 0
        token_usage_available = False

        def _track_usage(resp: LLMResponse) -> None:
            nonlocal \
                prompt_tokens, \
                completion_tokens, \
                total_tokens, \
                token_usage_available
            if resp.usage is not None:
                token_usage_available = True
                prompt_tokens += resp.usage.prompt_tokens or 0
                completion_tokens += resp.usage.completion_tokens or 0
                total_tokens += resp.usage.total_tokens or 0

        tracer.record(
            step=0,
            state=AgentState.INITIALIZE.value,
            event="run_initialized",
            detail=f"mode={request.mode.value}, max_rounds={max_rounds}",
        )

        stopping_reason = StoppingReason.DECISION_BUDGET_EXHAUSTED
        provider_failed = False

        for step in range(1, max_rounds + 1):
            if time.perf_counter() >= deadline:
                stopping_reason = StoppingReason.DEADLINE_EXCEEDED
                tracer.record(step, AgentState.SYNTHESIZE.value, "deadline_exceeded")
                break

            # Reserve at least 1 LLM call for final synthesis
            if model_calls >= self._budget.max_llm_calls - 1:
                stopping_reason = StoppingReason.LLM_CALL_BUDGET_EXHAUSTED
                tracer.record(step, AgentState.SYNTHESIZE.value, "llm_budget_reached")
                break

            # SELECT_ACTION
            try:
                model_calls += 1
                action, resp = self._planner.select_action(
                    task=request.task,
                    mode=request.mode,
                    observations=observations,
                    evidence_count=ledger.count,
                    remaining_retrievals=self._budget.max_retrieval_ops
                    - retrieval_calls,
                )
                _track_usage(resp)
            except ActionParseError as exc:
                if model_calls < self._budget.max_llm_calls - 1:
                    try:
                        model_calls += 1
                        action, resp = self._planner.repair_action(
                            bad_output="", error_msg=str(exc)
                        )
                        _track_usage(resp)
                    except ActionParseError:
                        stopping_reason = StoppingReason.INVALID_ACTION_LIMIT
                        warnings.append("Planner returned malformed action JSON.")
                        tracer.record(
                            step,
                            AgentState.SELECT_ACTION.value,
                            "invalid_action_rejected",
                        )
                        break
                    except Exception as repair_exc:
                        provider_failed = True
                        stopping_reason = StoppingReason.PROVIDER_FAILURE
                        warnings.append(f"Provider error: {type(repair_exc).__name__}")
                        break
                else:
                    stopping_reason = StoppingReason.INVALID_ACTION_LIMIT
                    warnings.append("Planner returned malformed action JSON.")
                    break
            except Exception as exc:
                provider_failed = True
                stopping_reason = StoppingReason.PROVIDER_FAILURE
                warnings.append(f"Provider error: {type(exc).__name__}")
                tracer.record(step, AgentState.FAILED.value, "provider_failure")
                break

            tracer.record(
                step,
                AgentState.SELECT_ACTION.value,
                "action_selected",
                detail=f"tool={action.tool}",
            )

            # VALIDATE_ACTION
            if isinstance(action, FinishAction):
                stopping_reason = StoppingReason.COMPLETED_BY_MODEL
                tracer.record(step, AgentState.VALIDATE_ACTION.value, "finish_selected")
                break

            sig = normalize_action_signature(action)
            if sig in seen_signatures:
                stopping_reason = StoppingReason.DUPLICATE_ACTION_LOOP
                warnings.append(f"Stopped duplicate action loop: {action.tool}")
                tracer.record(
                    step,
                    AgentState.VALIDATE_ACTION.value,
                    "duplicate_action_rejected",
                    detail=f"tool={action.tool}",
                )
                break
            seen_signatures.add(sig)

            is_retrieval = isinstance(
                action, (SearchKnowledgeAction, SearchDocumentAction)
            )
            if is_retrieval and retrieval_calls >= self._budget.max_retrieval_ops:
                stopping_reason = StoppingReason.RETRIEVAL_BUDGET_EXHAUSTED
                tracer.record(
                    step, AgentState.VALIDATE_ACTION.value, "retrieval_budget_reached"
                )
                break

            # EXECUTE_TOOL
            t_tool = time.perf_counter()
            try:
                result = tools.execute(action, action_ref=f"step_{step}_{action.tool}")
            except ToolAuthorizationError as exc:
                warnings.append(str(exc))
                tracer.record(
                    step,
                    AgentState.EXECUTE_TOOL.value,
                    "tool_authorization_rejected",
                    detail=str(exc),
                )
                observations.append(f"Tool rejected: {exc}")
                continue
            except Exception as exc:
                warnings.append(f"Tool execution error: {type(exc).__name__}")
                tracer.record(step, AgentState.EXECUTE_TOOL.value, "tool_error")
                break

            tool_calls += 1
            if result.is_retrieval:
                retrieval_calls += 1

            observations.append(result.observation)
            tracer.record(
                step,
                AgentState.UPDATE_EVIDENCE.value,
                "tool_completed",
                detail=f"tool={action.tool}, ledger_count={ledger.count}",
                duration_ms=(time.perf_counter() - t_tool) * 1000,
                result_count=result.result_count,
            )

        # SYNTHESIZE & VALIDATE_OUTPUT
        status = AgentStatus.COMPLETE
        report = ""

        if provider_failed:
            status = AgentStatus.FAILED
            report = (
                "Agent execution failed due to an upstream model provider error. "
                "This is not an indication of missing document evidence."
            )
        elif ledger.count == 0:
            status = AgentStatus.PARTIAL
            if stopping_reason == StoppingReason.COMPLETED_BY_MODEL:
                stopping_reason = StoppingReason.INSUFFICIENT_EVIDENCE
            report = (
                "Insufficient evidence: no authorized document passages matched "
                "the requested task."
            )
        else:
            tracer.record(
                step=max_rounds + 1,
                state=AgentState.SYNTHESIZE.value,
                event="synthesis_started",
                detail=f"evidence_count={ledger.count}",
            )
            context = ledger.build_bounded_context()
            synth_prompt = build_synthesis_prompt(request.mode, request.task, context)
            estimated_input_tokens = estimate_tokens(synth_prompt)
            try:
                model_calls += 1
                synth_resp = self._llm.generate(
                    LLMRequest(
                        messages=[LLMMessage(role="user", content=synth_prompt)],
                        temperature=0.1,
                        max_tokens=self._budget.max_output_tokens,
                    )
                )
                _track_usage(synth_resp)
                report, cite_warnings, has_valid_cites = ledger.validate_citations(
                    synth_resp.content
                )
                warnings.extend(cite_warnings)
                if (
                    stopping_reason
                    not in (
                        StoppingReason.COMPLETED_BY_MODEL,
                        StoppingReason.DECISION_BUDGET_EXHAUSTED,
                    )
                    or not has_valid_cites
                ):
                    status = AgentStatus.PARTIAL
                tracer.record(
                    step=max_rounds + 1,
                    state=AgentState.VALIDATE_OUTPUT.value,
                    event="citation_validation_completed",
                    detail=f"warnings={len(cite_warnings)}",
                )
            except Exception as exc:
                status = AgentStatus.FAILED
                stopping_reason = StoppingReason.PROVIDER_FAILURE
                warnings.append(f"Synthesis failed: {type(exc).__name__}")
                report = (
                    "Synthesis failed due to an upstream model provider error. "
                    "Collected evidence is attached."
                )

        duration_ms = round((time.perf_counter() - t_start) * 1000, 2)
        tracer.record(
            step=max_rounds + 2,
            state=status.value.upper(),
            event="run_completed",
            detail=f"status={status.value}, reason={stopping_reason.value}",
            duration_ms=duration_ms,
        )

        return AgentResponse(
            run_id=run_id,
            mode=request.mode,
            status=status,
            report=report,
            structured_sections=_extract_sections(report),
            evidence=ledger.all_items(),
            trace=tracer.events,
            execution_metrics=ExecutionMetrics(
                duration_ms=duration_ms,
                model_calls=model_calls,
                retrieval_calls=retrieval_calls,
                tool_calls=tool_calls,
                evidence_count=ledger.count,
                prompt_tokens=prompt_tokens if token_usage_available else None,
                completion_tokens=completion_tokens if token_usage_available else None,
                total_tokens=total_tokens if token_usage_available else None,
                token_usage_available=token_usage_available,
                estimated_input_tokens=estimated_input_tokens or None,
                profile=request.profile.value,
            ),
            stopping_reason=stopping_reason.value,
            warnings=warnings,
        )


def get_agent_orchestrator() -> AgentOrchestrator:
    """FastAPI dependency constructing the AgentOrchestrator."""
    return AgentOrchestrator()
