"""Bounded agentic intelligence API endpoint."""

from __future__ import annotations

from typing import Annotated

from fastapi import APIRouter, Depends, HTTPException

from app.core.async_executor import ExecutorOverloadedError, run_blocking
from app.core.config import get_capacity_profile, get_settings
from app.core.workspace import get_workspace_id
from app.core.workspace_registry import get_workspace_registry
from app.services.agents import (
    AgentOrchestrator,
    AgentRequest,
    AgentResponse,
    get_agent_orchestrator,
)
from app.services.agents.models import ExecutionProfile

router = APIRouter(prefix="/agents", tags=["agents"])


@router.post("/run", response_model=AgentResponse)
async def run_agent(
    payload: AgentRequest,
    workspace_id: Annotated[str, Depends(get_workspace_id)],
    orchestrator: Annotated[AgentOrchestrator, Depends(get_agent_orchestrator)],
) -> AgentResponse:
    """Execute a bounded, workspace-scoped agentic knowledge workflow."""
    timeout = 85.0 if payload.profile == ExecutionProfile.DEEP_RESEARCH else 50.0
    try:
        result = await run_blocking(
            orchestrator.run,
            payload,
            workspace_id,
            timeout=min(timeout, get_capacity_profile().max_agent_deadline_seconds + 5),
            max_workers=get_settings().retrieval_executor_workers,
        )
    except ExecutorOverloadedError as exc:
        raise HTTPException(status_code=503, detail=str(exc)) from exc
    except TimeoutError as exc:
        raise HTTPException(
            status_code=504,
            detail="Agent execution exceeded request deadline.",
        ) from exc
    if result.execution:
        get_workspace_registry().save_history(
            workspace_id,
            result.execution.execution_id,
            "agent_execution",
            result.execution.model_dump(mode="json"),
        )
    return result
