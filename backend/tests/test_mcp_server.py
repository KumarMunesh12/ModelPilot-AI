from unittest.mock import AsyncMock

import pytest

from app.config import Settings
from app.database.db import DatabaseManager
from app.integrations.mcp_server import ModelPilotMCPToolkit, mcp
from app.providers.gemini_provider import GeminiResponse, GeminiUsage
from app.routing.model_registry import ModelRegistry
from app.routing.router import RoutingEngine
from app.schemas.task_plan import TaskExecutionPlan
from app.services.analytics_service import AnalyticsService
from app.services.execution_service import ExecutionService
from app.services.task_compiler import CompilationResult


@pytest.mark.asyncio
async def test_mcp_server_registers_all_six_tools():
    tools = await mcp.list_tools()
    names = {tool.name for tool in tools}
    assert names == {
        "analyze_task",
        "recommend_model",
        "estimate_cost",
        "get_routing_plan",
        "execute_task",
        "get_usage_stats",
    }


@pytest.mark.asyncio
async def test_mcp_toolkit_executes_all_six_tools(tmp_path):
    db_manager = DatabaseManager(f"sqlite+aiosqlite:///{tmp_path / 'mcp.db'}")
    await db_manager.init_db()
    analytics = AnalyticsService(db_manager=db_manager)

    settings = Settings(
        configured_gemini_models="gemini-3.5-flash-lite,gemini-3.5-flash,gemini-3.1-pro-preview",
        _env_file=None,
    )
    registry = ModelRegistry(settings=settings)
    router = RoutingEngine(registry=registry)

    plan = TaskExecutionPlan(
        task_type="code_explanation",
        programming_language="Python",
        framework=None,
        complexity_score=2,
        reasoning_required="low",
        context_required="low",
        risk_level="low",
        required_capabilities=["code_explanation"],
        estimated_input_tokens=300,
        estimated_output_tokens=200,
        explanation="Simple Python explanation.",
    )
    compiler = AsyncMock()
    compiler.analyze_task.return_value = CompilationResult(
        task_plan=plan,
        compiler_model="gemini-3.5-flash-lite",
        usage=GeminiUsage(input_tokens=60, output_tokens=40, total_tokens=100),
        latency_ms=90.0,
    )
    provider = AsyncMock()
    provider.generate.return_value = GeminiResponse(
        model="gemini-3.5-flash-lite",
        text="A Python generator yields values lazily.",
        usage=GeminiUsage(input_tokens=80, output_tokens=30, total_tokens=110),
        finish_reason="STOP",
        latency_ms=140.0,
    )
    exec_service = ExecutionService(
        provider=provider,
        compiler=compiler,
        routing_engine=router,
        registry=registry,
        persistence_hook=analytics.record_execution,
    )

    toolkit = ModelPilotMCPToolkit(
        compiler=compiler,
        router=router,
        registry=registry,
        execution_service=exec_service,
        analytics=analytics,
    )
    toolkit._db_initialized = True

    t1 = await toolkit.analyze_task("Explain Python generators")
    assert t1["task_plan"]["complexity_score"] == 2

    t2 = await toolkit.recommend_model("Explain Python generators")
    assert t2["recommended_model"] == "gemini-3.5-flash-lite"

    t3 = toolkit.estimate_cost(plan.model_dump(), "gemini-3.5-flash-lite")
    assert t3["found"] is True
    assert t3["estimated_cost_usd"] is not None

    t4 = await toolkit.get_routing_plan("Explain Python generators")
    assert t4["selected_model"] == "gemini-3.5-flash-lite"

    t5 = await toolkit.execute_task("Explain Python generators")
    assert t5["execution_status"] == "completed"
    assert t5["actual_cost"] is not None

    t6 = await toolkit.get_usage_stats()
    assert t6["total_executions"] == 1
    assert t6["token_usage"]["total_tokens"] == 110

    await db_manager.close()
