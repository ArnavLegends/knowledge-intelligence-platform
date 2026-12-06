"""Bounded agentic intelligence API endpoint."""

from __future__ import annotations

from typing import Annotated

from fastapi import APIRouter, Depends, HTTPException

from app.core.async_executor import ExecutorOverloadedError, run_blocking
from app.core.workspace import get_workspace_id
from app.services.agents import (
    AgentOrchestrator,
    AgentRequest,
    AgentResponse,
    get_agent_orchestrator,
)

router = APIRouter(prefix="/agents", tags=["agents"])


@router.post("/run", response_model=AgentResponse)
async def run_agent(
    payload: AgentRequest,
    workspace_id: Annotated[str, Depends(get_workspace_id)],
    orchestrator: Annotated[AgentOrchestrator, Depends(get_agent_orchestrator)],
) -> AgentResponse:
    """Execute a bounded, workspace-scoped agentic knowledge workflow."""
    try:
        return await run_blocking(
            orchestrator.run,
            payload,
            workspace_id,
            timeout=50.0,
        )
    except ExecutorOverloadedError as exc:
        raise HTTPException(status_code=503, detail=str(exc)) from exc
    except TimeoutError as exc:
        raise HTTPException(
            status_code=504,
            detail="Agent execution exceeded request deadline.",
        ) from exc
