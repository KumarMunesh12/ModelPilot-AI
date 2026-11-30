from __future__ import annotations

from fastapi import APIRouter, Depends, HTTPException, Query
from pydantic import BaseModel, Field

from app.routing.router import RoutingStrategy
from app.schemas.task_plan import TaskExecutionPlan
from app.services.execution_service import (
    ExecutionError,
    ExecutionResult,
    ExecutionService,
    get_execution_service,
)

router = APIRouter(prefix="/api", tags=["execution"])


class ExecuteTaskRequest(BaseModel):
    task: str = Field(..., min_length=3, max_length=50_000)
    context: str | None = Field(default=None, max_length=100_000)
    budget_usd: float | None = Field(default=None, ge=0.0)
    strategy: RoutingStrategy = "auto"
    task_plan: TaskExecutionPlan | None = None
    model_override: str | None = None
    system_instruction: str | None = Field(default=None, max_length=10_000)
    temperature: float | None = Field(default=None, ge=0.0, le=2.0)
    max_output_tokens: int | None = Field(default=None, ge=1, le=65_536)


@router.post("/execute-task", response_model=ExecutionResult)
async def execute_task(
    request: ExecuteTaskRequest,
    service: ExecutionService = Depends(get_execution_service),
) -> ExecutionResult:
    """Analyze, route, and execute a coding task using the selected Google Gemini model."""
    try:
        return await service.execute_task(
            task=request.task,
            context=request.context,
            budget_usd=request.budget_usd,
            strategy=request.strategy,
            task_plan=request.task_plan,
            model_override=request.model_override,
            system_instruction=request.system_instruction,
            temperature=request.temperature,
            max_output_tokens=request.max_output_tokens,
        )
    except ExecutionError as exc:
        raise HTTPException(
            status_code=exc.status_code,
            detail={
                "error": exc.message,
                "attempts": [a.model_dump() for a in exc.attempts],
            },
        ) from exc


@router.get("/executions")
async def list_executions(
    limit: int = Query(default=25, ge=1, le=200),
    service: ExecutionService = Depends(get_execution_service),
) -> dict:
    """List recent execution records."""
    items = service.list_recent_executions(limit=limit)
    return {
        "count": len(items),
        "executions": [item.model_dump() for item in items],
    }
