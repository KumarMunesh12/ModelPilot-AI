from datetime import datetime, timezone
from unittest.mock import AsyncMock

import pytest

from app.config import Settings
from app.database.db import DatabaseManager
from app.providers.gemini_provider import GeminiResponse, GeminiUsage
from app.routing.model_registry import ModelRegistry
from app.routing.router import RoutingEngine
from app.schemas.task_plan import TaskExecutionPlan
from app.services.analytics_service import AnalyticsService
from app.services.execution_service import (
    ExecutionResult,
    ExecutionService,
    ExecutionUsage,
)
from app.services.task_compiler import CompilationResult


@pytest.mark.asyncio
async def test_sqlite_persistence_and_analytics_calculations(tmp_path):
    db_file = tmp_path / "test_modelpilot.db"
    db_manager = DatabaseManager(f"sqlite+aiosqlite:///{db_file}")
    await db_manager.init_db()
    analytics = AnalyticsService(db_manager=db_manager)

    plan_simple = TaskExecutionPlan(
        task_type="code_explanation",
        programming_language="Python",
        framework=None,
        complexity_score=2,
        reasoning_required="low",
        context_required="low",
        risk_level="low",
        required_capabilities=["code_explanation"],
        estimated_input_tokens=200,
        estimated_output_tokens=200,
        explanation="Simple explanation.",
    )
    plan_complex = TaskExecutionPlan(
        task_type="backend_development",
        programming_language="Python",
        framework="FastAPI",
        complexity_score=8,
        reasoning_required="high",
        context_required="medium",
        risk_level="high",
        required_capabilities=["architecture", "security_analysis"],
        estimated_input_tokens=1000,
        estimated_output_tokens=1500,
        explanation="Complex auth system.",
    )

    await analytics.record_execution(
        ExecutionResult(
            task_id="task_1",
            selected_model="gemini-3.5-flash-lite",
            execution_status="completed",
            result="Answer 1",
            usage=ExecutionUsage(input_tokens=100, output_tokens=50, total_tokens=150),
            estimated_cost=0.0005,
            actual_cost=0.000155,
            latency_ms=200.0,
            created_at=datetime.now(timezone.utc).isoformat(),
            task_plan=plan_simple,
        )
    )
    await analytics.record_execution(
        ExecutionResult(
            task_id="task_2",
            selected_model="gemini-3.1-pro-preview",
            execution_status="failed",
            result="",
            usage=ExecutionUsage(),
            estimated_cost=0.02,
            actual_cost=None,
            latency_ms=400.0,
            created_at=datetime.now(timezone.utc).isoformat(),
            task_plan=plan_complex,
        )
    )

    stats = await analytics.get_analytics()
    assert stats["total_tasks"] == 2
    assert stats["total_executions"] == 2
    assert stats["failed_requests"] == 1
    assert stats["requests_per_model"]["gemini-3.5-flash-lite"] == 1
    assert stats["requests_per_model"]["gemini-3.1-pro-preview"] == 1
    assert stats["token_usage"]["input_tokens"] == 100
    assert stats["token_usage"]["output_tokens"] == 50
    assert stats["token_usage"]["total_tokens"] == 150
    assert stats["costs"]["actual_total_usd"] == pytest.approx(0.000155)
    assert stats["costs"]["estimated_total_usd"] == pytest.approx(0.0205)
    assert stats["average_latency_ms"] == 300.0

    rows = await analytics.list_executions(limit=10)
    assert len(rows) == 2

    await db_manager.close()


@pytest.mark.asyncio
async def test_baseline_comparison_calculates_real_savings(tmp_path):
    db_manager = DatabaseManager(f"sqlite+aiosqlite:///{tmp_path / 'cmp.db'}")
    await db_manager.init_db()
    analytics = AnalyticsService(db_manager=db_manager)

    settings = Settings(
        configured_gemini_models="gemini-3.5-flash-lite,gemini-3.5-flash,gemini-3.1-pro-preview",
        _env_file=None,
    )
    registry = ModelRegistry(settings=settings)
    router = RoutingEngine(registry=registry)

    compiler = AsyncMock()
    compiler.analyze_task.return_value = CompilationResult(
        task_plan=TaskExecutionPlan(
            task_type="code_explanation",
            programming_language="Python",
            framework=None,
            complexity_score=2,
            reasoning_required="low",
            context_required="low",
            risk_level="low",
            required_capabilities=["code_explanation"],
            estimated_input_tokens=200,
            estimated_output_tokens=200,
            explanation="Simple task.",
        ),
        compiler_model="gemini-3.5-flash-lite",
        usage=GeminiUsage(input_tokens=50, output_tokens=50, total_tokens=100),
        latency_ms=100.0,
    )

    provider = AsyncMock()
    provider.generate.side_effect = [
        GeminiResponse(
            model="gemini-3.5-flash-lite",
            text="Routed answer",
            usage=GeminiUsage(input_tokens=1000, output_tokens=500, total_tokens=1500),
            finish_reason="STOP",
            latency_ms=150.0,
        ),
        GeminiResponse(
            model="gemini-3.5-flash",
            text="Baseline answer",
            usage=GeminiUsage(input_tokens=1000, output_tokens=500, total_tokens=1500),
            finish_reason="STOP",
            latency_ms=300.0,
        ),
    ]

    exec_service = ExecutionService(
        provider=provider,
        compiler=compiler,
        routing_engine=router,
        registry=registry,
        persistence_hook=analytics.record_execution,
    )

    comparison = await analytics.run_baseline_comparison(
        execution_service=exec_service,
        task="Explain list comprehension in Python.",
        baseline_model="gemini-3.5-flash",
    )
    assert comparison["comparable"] is True
    assert comparison["routed_execution"]["selected_model"] == "gemini-3.5-flash-lite"
    assert comparison["baseline_execution"]["selected_model"] == "gemini-3.5-flash"
    assert comparison["savings_usd"] > 0
    assert comparison["savings_percent"] > 0

    await db_manager.close()
