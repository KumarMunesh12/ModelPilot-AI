from __future__ import annotations

from fastapi import APIRouter, Depends, HTTPException, Query
from pydantic import BaseModel, Field

from app.services.analytics_service import AnalyticsService, get_analytics_service
from app.services.execution_service import (
    ExecutionError,
    ExecutionService,
    get_execution_service,
)

router = APIRouter(prefix="/api", tags=["analytics"])


class BaselineComparisonRequest(BaseModel):
    task: str = Field(..., min_length=3, max_length=50_000)
    baseline_model: str = Field(default="gemini-3.5-flash")
    context: str | None = Field(default=None, max_length=100_000)
    budget_usd: float | None = Field(default=None, ge=0.0)


@router.get("/analytics")
async def get_analytics(
    analytics: AnalyticsService = Depends(get_analytics_service),
) -> dict:
    """Return real usage analytics computed strictly from SQLite records."""
    return await analytics.get_analytics()


@router.get("/analytics/executions")
async def get_persisted_executions(
    limit: int = Query(default=50, ge=1, le=200),
    analytics: AnalyticsService = Depends(get_analytics_service),
) -> dict:
    """Return persisted execution history from SQLite."""
    items = await analytics.list_executions(limit=limit)
    return {"count": len(items), "executions": items}


@router.post("/analytics/compare")
async def compare_against_baseline(
    request: BaselineComparisonRequest,
    analytics: AnalyticsService = Depends(get_analytics_service),
    execution_service: ExecutionService = Depends(get_execution_service),
) -> dict:
    """Run both ModelPilot auto-routing and a fixed Gemini baseline model on the same task."""
    try:
        return await analytics.run_baseline_comparison(
            execution_service=execution_service,
            task=request.task,
            baseline_model=request.baseline_model,
            context=request.context,
            budget_usd=request.budget_usd,
        )
    except ExecutionError as exc:
        raise HTTPException(
            status_code=exc.status_code,
            detail={
                "error": exc.message,
                "attempts": [a.model_dump() for a in exc.attempts],
            },
        ) from exc
