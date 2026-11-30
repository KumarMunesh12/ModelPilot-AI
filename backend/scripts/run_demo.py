"""Real 3-task ModelPilot AI demonstration script using live Google Gemini API calls."""

from __future__ import annotations

import asyncio
import json

from app.config import Settings
from app.database.db import DatabaseManager
from app.providers.gemini_provider import GeminiProvider
from app.routing.model_registry import ModelRegistry
from app.routing.router import RoutingEngine
from app.services.analytics_service import AnalyticsService
from app.services.execution_service import ExecutionService
from app.services.task_compiler import TaskCompilerService

DEMO_TASKS = [
    (
        "TASK 1 (Simple)",
        "Explain this Python function: def fib(n): return n if n < 2 else fib(n-1) + fib(n-2)",
    ),
    (
        "TASK 2 (Medium)",
        "Create a React registration component with validation.",
    ),
    (
        "TASK 3 (Complex)",
        "Design a FastAPI authentication system with JWT, database models and role-based authorization.",
    ),
]


async def main() -> None:
    settings = Settings(
        compiler_model="gemini-3.5-flash-lite",
        configured_gemini_models="gemini-3.5-flash-lite,gemini-3.5-flash,gemini-3.1-pro-preview",
    )
    db = DatabaseManager(settings.database_url)
    await db.init_db()
    analytics = AnalyticsService(db_manager=db)
    provider = GeminiProvider(settings=settings)
    registry = ModelRegistry(settings=settings)
    router = RoutingEngine(registry=registry)
    compiler = TaskCompilerService(provider=provider, settings=settings)
    exec_service = ExecutionService(
        provider=provider,
        compiler=compiler,
        routing_engine=router,
        registry=registry,
        persistence_hook=analytics.record_execution,
    )

    print("=== ModelPilot AI — Live 3-Task Gemini Demonstration ===\n")
    for label, task_text in DEMO_TASKS:
        print(f"--- {label} ---")
        print(f"Task: {task_text}")
        res = await exec_service.execute_task(task=task_text, strategy="auto")
        plan = res.task_plan
        print(
            f"TEP: type={plan.task_type}, complexity={plan.complexity_score}/10, "
            f"lang={plan.programming_language}, risk={plan.risk_level}, "
            f"caps={plan.required_capabilities}"
        )
        print(f"Selected Model: {res.selected_model}")
        if res.routing_decision:
            print(f"Routing Reason: {res.routing_decision.reason}")
        print(
            f"Usage: in={res.usage.input_tokens}, out={res.usage.output_tokens}, "
            f"total={res.usage.total_tokens}, thoughts={res.usage.thoughts_tokens}"
        )
        print(
            f"Cost: est=${res.estimated_cost}, actual=${res.actual_cost} | "
            f"Latency: {res.latency_ms} ms"
        )
        print(f"Response Preview: {res.result[:160].replace(chr(10), ' ')}...\n")

    print("--- Baseline Comparison (Task 1: Auto-Routed vs Fixed gemini-3.5-flash) ---")
    cmp = await analytics.run_baseline_comparison(
        execution_service=exec_service,
        task=DEMO_TASKS[0][1],
        baseline_model="gemini-3.5-flash",
    )
    print(
        json.dumps(
            {
                "comparable": cmp["comparable"],
                "routed_model": cmp["routed_execution"]["selected_model"],
                "routed_cost_usd": cmp["routed_execution"]["actual_cost"],
                "baseline_model": cmp["baseline_execution"]["selected_model"],
                "baseline_cost_usd": cmp["baseline_execution"]["actual_cost"],
                "savings_usd": cmp["savings_usd"],
                "savings_percent": cmp["savings_percent"],
            },
            indent=2,
        )
    )

    print("\n--- SQLite Usage Analytics Summary ---")
    stats = await analytics.get_analytics()
    print(json.dumps(stats, indent=2))
    await db.close()


if __name__ == "__main__":
    asyncio.run(main())
