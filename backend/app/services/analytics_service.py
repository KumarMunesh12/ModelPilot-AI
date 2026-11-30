from __future__ import annotations

import uuid
from datetime import datetime, timezone
from typing import Any

from sqlalchemy import desc, func, select

from app.database.db import DatabaseManager, get_db_manager
from app.database.models import ExecutionRecord, TaskRecord
from app.services.execution_service import ExecutionResult, ExecutionService


class AnalyticsService:
    """Persists execution metrics in SQLite and computes real, non-fabricated analytics."""

    def __init__(self, db_manager: DatabaseManager | None = None) -> None:
        self._db = db_manager or get_db_manager()

    async def record_execution(self, result: ExecutionResult) -> None:
        """Persist task metadata (no raw code/prompts) and execution metrics to SQLite."""
        plan = result.task_plan
        task_category = plan.task_type if plan else "direct_execution"
        language = plan.programming_language if plan else None
        complexity = plan.complexity_score if plan else 0
        risk_level = plan.risk_level if plan else None

        try:
            created_dt = datetime.fromisoformat(result.created_at)
        except ValueError:
            created_dt = datetime.now(timezone.utc)

        async with self._db.session_factory() as session:
            existing_task = await session.get(TaskRecord, result.task_id)
            if existing_task is None:
                session.add(
                    TaskRecord(
                        task_id=result.task_id,
                        task_category=task_category,
                        programming_language=language,
                        complexity=complexity,
                        risk_level=risk_level,
                        created_at=created_dt,
                    )
                )

            session.add(
                ExecutionRecord(
                    execution_id=f"exec_{uuid.uuid4().hex[:12]}",
                    task_id=result.task_id,
                    selected_model=result.selected_model,
                    execution_status=result.execution_status,
                    input_tokens=result.usage.input_tokens,
                    output_tokens=result.usage.output_tokens,
                    total_tokens=result.usage.total_tokens,
                    thoughts_tokens=result.usage.thoughts_tokens,
                    estimated_cost=result.estimated_cost,
                    actual_cost=result.actual_cost,
                    latency_ms=result.latency_ms,
                    created_at=created_dt,
                )
            )
            await session.commit()

    async def list_executions(self, limit: int = 50) -> list[dict[str, Any]]:
        """Return recent persisted executions joined with task metadata."""
        async with self._db.session_factory() as session:
            stmt = (
                select(ExecutionRecord, TaskRecord)
                .join(TaskRecord, ExecutionRecord.task_id == TaskRecord.task_id)
                .order_by(desc(ExecutionRecord.created_at))
                .limit(limit)
            )
            rows = (await session.execute(stmt)).all()

        items: list[dict[str, Any]] = []
        for exec_rec, task_rec in rows:
            items.append(
                {
                    "execution_id": exec_rec.execution_id,
                    "task_id": exec_rec.task_id,
                    "task_category": task_rec.task_category,
                    "programming_language": task_rec.programming_language,
                    "complexity": task_rec.complexity,
                    "risk_level": task_rec.risk_level,
                    "selected_model": exec_rec.selected_model,
                    "execution_status": exec_rec.execution_status,
                    "input_tokens": exec_rec.input_tokens,
                    "output_tokens": exec_rec.output_tokens,
                    "total_tokens": exec_rec.total_tokens,
                    "thoughts_tokens": exec_rec.thoughts_tokens,
                    "estimated_cost": exec_rec.estimated_cost,
                    "actual_cost": exec_rec.actual_cost,
                    "latency_ms": exec_rec.latency_ms,
                    "created_at": exec_rec.created_at.isoformat() if exec_rec.created_at else None,
                }
            )
        return items

    async def get_analytics(self) -> dict[str, Any]:
        """Compute aggregate analytics strictly from actual SQLite database records."""
        async with self._db.session_factory() as session:
            total_tasks = (await session.execute(select(func.count(TaskRecord.task_id)))).scalar() or 0
            total_executions = (
                await session.execute(select(func.count(ExecutionRecord.execution_id)))
            ).scalar() or 0
            failed_requests = (
                await session.execute(
                    select(func.count(ExecutionRecord.execution_id)).where(
                        ExecutionRecord.execution_status == "failed"
                    )
                )
            ).scalar() or 0

            agg_stmt = select(
                func.coalesce(func.sum(ExecutionRecord.input_tokens), 0),
                func.coalesce(func.sum(ExecutionRecord.output_tokens), 0),
                func.coalesce(func.sum(ExecutionRecord.total_tokens), 0),
                func.coalesce(func.sum(ExecutionRecord.estimated_cost), 0.0),
                func.coalesce(func.sum(ExecutionRecord.actual_cost), 0.0),
                func.avg(ExecutionRecord.latency_ms),
            )
            agg_row = (await session.execute(agg_stmt)).one()

            by_model_stmt = (
                select(
                    ExecutionRecord.selected_model,
                    func.count(ExecutionRecord.execution_id),
                    func.coalesce(func.sum(ExecutionRecord.input_tokens), 0),
                    func.coalesce(func.sum(ExecutionRecord.output_tokens), 0),
                    func.coalesce(func.sum(ExecutionRecord.total_tokens), 0),
                    func.coalesce(func.sum(ExecutionRecord.estimated_cost), 0.0),
                    func.coalesce(func.sum(ExecutionRecord.actual_cost), 0.0),
                    func.avg(ExecutionRecord.latency_ms),
                )
                .group_by(ExecutionRecord.selected_model)
                .order_by(desc(func.count(ExecutionRecord.execution_id)))
            )
            model_rows = (await session.execute(by_model_stmt)).all()

        total_input_tokens = int(agg_row[0] or 0)
        total_output_tokens = int(agg_row[1] or 0)
        total_tokens = int(agg_row[2] or 0)
        total_estimated_cost = round(float(agg_row[3] or 0.0), 8)
        total_actual_cost = round(float(agg_row[4] or 0.0), 8)
        avg_latency_ms = round(float(agg_row[5]), 2) if agg_row[5] is not None else 0.0

        models_breakdown = [
            {
                "model_id": row[0],
                "requests": int(row[1]),
                "input_tokens": int(row[2] or 0),
                "output_tokens": int(row[3] or 0),
                "total_tokens": int(row[4] or 0),
                "estimated_cost": round(float(row[5] or 0.0), 8),
                "actual_cost": round(float(row[6] or 0.0), 8),
                "average_latency_ms": round(float(row[7]), 2) if row[7] is not None else 0.0,
            }
            for row in model_rows
        ]

        requests_per_model = {item["model_id"]: item["requests"] for item in models_breakdown}

        return {
            "total_tasks": int(total_tasks),
            "total_executions": int(total_executions),
            "failed_requests": int(failed_requests),
            "requests_per_model": requests_per_model,
            "token_usage": {
                "input_tokens": total_input_tokens,
                "output_tokens": total_output_tokens,
                "total_tokens": total_tokens,
            },
            "costs": {
                "estimated_total_usd": total_estimated_cost,
                "actual_total_usd": total_actual_cost,
                "variance_usd": round(total_actual_cost - total_estimated_cost, 8),
            },
            "average_latency_ms": avg_latency_ms,
            "by_model": models_breakdown,
        }

    async def run_baseline_comparison(
        self,
        *,
        execution_service: ExecutionService,
        task: str,
        baseline_model: str,
        context: str | None = None,
        budget_usd: float | None = None,
    ) -> dict[str, Any]:
        """Execute the same task with ModelPilot routing AND a fixed baseline Gemini model.

        Only reports savings when both executions actually completed with comparable actual costs.
        """
        routed_result = await execution_service.execute_task(
            task=task,
            context=context,
            budget_usd=budget_usd,
            strategy="auto",
        )
        baseline_result = await execution_service.execute_task(
            task=task,
            context=context,
            task_plan=routed_result.task_plan,
            model_override=baseline_model,
        )

        comparable = (
            routed_result.execution_status == "completed"
            and baseline_result.execution_status == "completed"
            and routed_result.actual_cost is not None
            and baseline_result.actual_cost is not None
        )

        savings_usd: float | None = None
        savings_percent: float | None = None
        comparison_note: str

        if comparable:
            savings_usd = round(baseline_result.actual_cost - routed_result.actual_cost, 8)
            if baseline_result.actual_cost > 0:
                savings_percent = round((savings_usd / baseline_result.actual_cost) * 100.0, 2)
            comparison_note = (
                "Measured from two real Gemini executions using verified standard-tier pricing."
            )
        else:
            comparison_note = (
                "Savings cannot be claimed because comparable actual cost metadata was unavailable for one or both runs."
            )

        return {
            "comparable": comparable,
            "comparison_note": comparison_note,
            "savings_usd": savings_usd,
            "savings_percent": savings_percent,
            "routed_execution": routed_result.model_dump(),
            "baseline_execution": baseline_result.model_dump(),
        }


_default_analytics: AnalyticsService | None = None


def get_analytics_service() -> AnalyticsService:
    global _default_analytics
    if _default_analytics is None:
        _default_analytics = AnalyticsService()
    return _default_analytics
