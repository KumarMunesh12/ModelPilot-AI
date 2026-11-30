from __future__ import annotations

import asyncio
from typing import Any

from mcp.server.fastmcp import FastMCP

from app.database.db import get_db_manager
from app.routing.model_registry import ModelRegistry, get_model_registry
from app.routing.router import RoutingEngine, RoutingStrategy, get_routing_engine
from app.schemas.task_plan import TaskExecutionPlan
from app.services.analytics_service import AnalyticsService, get_analytics_service
from app.services.execution_service import ExecutionService, get_execution_service
from app.services.task_compiler import TaskCompilerService, get_task_compiler

mcp = FastMCP(
    "ModelPilot AI",
    instructions=(
        "ModelPilot AI provides intelligent Gemini task compilation, cost-aware model routing, "
        "real Gemini task execution, and usage analytics for coding agents."
    ),
)


class ModelPilotMCPToolkit:
    """Reusable MCP tool implementation delegating directly to internal ModelPilot services."""

    def __init__(
        self,
        compiler: TaskCompilerService | None = None,
        router: RoutingEngine | None = None,
        registry: ModelRegistry | None = None,
        execution_service: ExecutionService | None = None,
        analytics: AnalyticsService | None = None,
    ) -> None:
        self.compiler = compiler or get_task_compiler()
        self.router = router or get_routing_engine()
        self.registry = registry or get_model_registry()
        self.execution_service = execution_service or get_execution_service()
        self.analytics = analytics or get_analytics_service()
        self._db_initialized = False

    async def _ensure_db(self) -> None:
        if not self._db_initialized:
            db = get_db_manager()
            await db.init_db()
            self.execution_service.set_persistence_hook(self.analytics.record_execution)
            self._db_initialized = True

    async def analyze_task(self, task: str, context: str | None = None) -> dict[str, Any]:
        compiled = await self.compiler.analyze_task(task=task, context=context)
        return {
            "task_plan": compiled.task_plan.model_dump(),
            "compiler_model": compiled.compiler_model,
            "latency_ms": compiled.latency_ms,
        }

    async def recommend_model(
        self,
        task: str,
        budget_usd: float | None = None,
        strategy: RoutingStrategy = "auto",
    ) -> dict[str, Any]:
        compiled = await self.compiler.analyze_task(task=task)
        decision = self.router.route(
            task_plan=compiled.task_plan,
            budget_usd=budget_usd,
            strategy=strategy,
        )
        return {
            "recommended_model": decision.selected_model,
            "display_name": decision.display_name,
            "estimated_cost": decision.estimated_cost,
            "complexity": decision.complexity,
            "reason": decision.reason,
            "fallback_models": decision.fallback_models,
        }

    def estimate_cost(self, task_plan: dict[str, Any], model_id: str) -> dict[str, Any]:
        validated_plan = TaskExecutionPlan.model_validate(task_plan)
        spec = self.registry.get_model(model_id)
        if spec is None:
            return {
                "model_id": model_id,
                "found": False,
                "estimated_cost_usd": None,
                "note": f"Model '{model_id}' is not in the configured Gemini registry.",
            }
        est_cost = spec.estimate_cost(
            validated_plan.estimated_input_tokens,
            validated_plan.estimated_output_tokens,
        )
        return {
            "model_id": spec.model_id,
            "display_name": spec.display_name,
            "found": True,
            "pricing_status": spec.pricing_status,
            "estimated_input_tokens": validated_plan.estimated_input_tokens,
            "estimated_output_tokens": validated_plan.estimated_output_tokens,
            "estimated_cost_usd": est_cost,
            "note": spec.pricing_note or "Pricing unverified.",
        }

    async def get_routing_plan(
        self,
        task: str,
        budget_usd: float | None = None,
        strategy: RoutingStrategy = "auto",
    ) -> dict[str, Any]:
        compiled = await self.compiler.analyze_task(task=task)
        decision = self.router.route(
            task_plan=compiled.task_plan,
            budget_usd=budget_usd,
            strategy=strategy,
        )
        return {
            "task_analysis": compiled.task_plan.model_dump(),
            "selected_model": decision.selected_model,
            "execution_strategy": {
                "strategy": decision.strategy,
                "estimated_cost": decision.estimated_cost,
                "reason": decision.reason,
                "fallback_models": decision.fallback_models,
                "candidates": [c.model_dump() for c in decision.candidates],
            },
        }

    async def execute_task(
        self,
        task: str,
        context: str | None = None,
        budget_usd: float | None = None,
        strategy: RoutingStrategy = "auto",
    ) -> dict[str, Any]:
        await self._ensure_db()
        result = await self.execution_service.execute_task(
            task=task,
            context=context,
            budget_usd=budget_usd,
            strategy=strategy,
        )
        return {
            "task_id": result.task_id,
            "selected_model": result.selected_model,
            "execution_status": result.execution_status,
            "result": result.result,
            "usage": result.usage.model_dump(),
            "estimated_cost": result.estimated_cost,
            "actual_cost": result.actual_cost,
            "actual_cost_note": result.actual_cost_note,
            "latency_ms": result.latency_ms,
        }

    async def get_usage_stats(self) -> dict[str, Any]:
        await self._ensure_db()
        return await self.analytics.get_analytics()


_toolkit = ModelPilotMCPToolkit()


@mcp.tool()
async def analyze_task(task: str, context: str | None = None) -> dict[str, Any]:
    """Analyze a coding task using Google Gemini and return a validated Task Execution Plan."""
    return await _toolkit.analyze_task(task=task, context=context)


@mcp.tool()
async def recommend_model(
    task: str,
    budget_usd: float | None = None,
    strategy: RoutingStrategy = "auto",
) -> dict[str, Any]:
    """Recommend the lowest-cost eligible Google Gemini model for a coding task."""
    return await _toolkit.recommend_model(task=task, budget_usd=budget_usd, strategy=strategy)


@mcp.tool()
def estimate_cost(task_plan: dict[str, Any], model_id: str) -> dict[str, Any]:
    """Estimate input/output token cost in USD for a Task Execution Plan on a specific Gemini model."""
    return _toolkit.estimate_cost(task_plan=task_plan, model_id=model_id)


@mcp.tool()
async def get_routing_plan(
    task: str,
    budget_usd: float | None = None,
    strategy: RoutingStrategy = "auto",
) -> dict[str, Any]:
    """Return the complete Task Execution Plan, selected Gemini model, and fallback strategy."""
    return await _toolkit.get_routing_plan(task=task, budget_usd=budget_usd, strategy=strategy)


@mcp.tool()
async def execute_task(
    task: str,
    context: str | None = None,
    budget_usd: float | None = None,
    strategy: RoutingStrategy = "auto",
) -> dict[str, Any]:
    """Compile, route, and execute a coding task through Google Gemini, returning real usage metrics."""
    return await _toolkit.execute_task(
        task=task,
        context=context,
        budget_usd=budget_usd,
        strategy=strategy,
    )


@mcp.tool()
async def get_usage_stats() -> dict[str, Any]:
    """Retrieve recorded ModelPilot usage analytics, token totals, costs, and model distribution."""
    return await _toolkit.get_usage_stats()


def main() -> None:
    """Run the ModelPilot AI MCP server over stdio transport."""
    mcp.run(transport="stdio")


if __name__ == "__main__":
    main()
