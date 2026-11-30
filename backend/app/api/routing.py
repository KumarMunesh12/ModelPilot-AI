from __future__ import annotations

from fastapi import APIRouter, Depends, HTTPException
from pydantic import BaseModel, Field, model_validator

from app.routing.router import (
    NoEligibleModelError,
    RoutingDecision,
    RoutingEngine,
    RoutingStrategy,
    get_routing_engine,
)
from app.schemas.task_plan import TaskExecutionPlan
from app.services.task_compiler import (
    TaskCompilationError,
    TaskCompilerService,
    get_task_compiler,
)

router = APIRouter(prefix="/api", tags=["routing"])


class RouteTaskRequest(BaseModel):
    task: str | None = Field(default=None, min_length=3, max_length=50_000)
    context: str | None = Field(default=None, max_length=100_000)
    task_plan: TaskExecutionPlan | None = None
    budget_usd: float | None = Field(default=None, ge=0.0)
    strategy: RoutingStrategy = "auto"

    @model_validator(mode="after")
    def _require_task_or_plan(self) -> "RouteTaskRequest":
        if self.task is None and self.task_plan is None:
            raise ValueError("Either 'task' or 'task_plan' must be provided.")
        return self


class RouteTaskResponse(RoutingDecision):
    task_plan: TaskExecutionPlan


@router.post("/route-task", response_model=RouteTaskResponse)
async def route_task(
    request: RouteTaskRequest,
    compiler: TaskCompilerService = Depends(get_task_compiler),
    routing_engine: RoutingEngine = Depends(get_routing_engine),
) -> RouteTaskResponse:
    """Route a coding task (or pre-compiled TaskExecutionPlan) to the lowest-cost eligible Gemini model."""
    task_plan = request.task_plan
    if task_plan is None:
        try:
            compiled = await compiler.analyze_task(task=request.task or "", context=request.context)
            task_plan = compiled.task_plan
        except TaskCompilationError as exc:
            raise HTTPException(
                status_code=exc.status_code,
                detail={"error": exc.message, "details": exc.details},
            ) from exc

    try:
        decision = routing_engine.route(
            task_plan=task_plan,
            budget_usd=request.budget_usd,
            strategy=request.strategy,
        )
    except NoEligibleModelError as exc:
        raise HTTPException(
            status_code=422,
            detail={
                "error": exc.message,
                "rejections": [r.model_dump() for r in exc.rejections],
            },
        ) from exc

    return RouteTaskResponse(
        **decision.model_dump(),
        task_plan=task_plan,
    )
