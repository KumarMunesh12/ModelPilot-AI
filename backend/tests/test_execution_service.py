from unittest.mock import AsyncMock

import pytest
from fastapi.testclient import TestClient

from app.config import Settings
from app.main import app
from app.providers.gemini_provider import (
    GeminiAuthenticationError,
    GeminiRateLimitError,
    GeminiResponse,
    GeminiUsage,
)
from app.routing.model_registry import ModelRegistry
from app.routing.router import RoutingEngine
from app.schemas.task_plan import TaskExecutionPlan
from app.services.execution_service import (
    ExecutionError,
    ExecutionService,
    get_execution_service,
)
from app.services.task_compiler import CompilationResult


def _build_service(provider_mock, plan: TaskExecutionPlan):
    settings = Settings(
        configured_gemini_models="gemini-3.5-flash-lite,gemini-3.5-flash,gemini-3.1-pro-preview",
        _env_file=None,
    )
    registry = ModelRegistry(settings=settings)
    router = RoutingEngine(registry=registry)
    compiler_mock = AsyncMock()
    compiler_mock.analyze_task.return_value = CompilationResult(
        task_plan=plan,
        compiler_model="gemini-3.5-flash-lite",
        usage=GeminiUsage(input_tokens=80, output_tokens=60, total_tokens=140),
        latency_ms=100.0,
    )
    return ExecutionService(
        provider=provider_mock,
        compiler=compiler_mock,
        routing_engine=router,
        registry=registry,
    )


def _simple_plan() -> TaskExecutionPlan:
    return TaskExecutionPlan(
        task_type="code_explanation",
        programming_language="Python",
        framework=None,
        complexity_score=2,
        reasoning_required="low",
        context_required="low",
        risk_level="low",
        required_capabilities=["code_explanation"],
        estimated_input_tokens=200,
        estimated_output_tokens=300,
        explanation="Simple Python explanation.",
    )


@pytest.mark.asyncio
async def test_execute_task_success_with_real_cost_calculation():
    provider = AsyncMock()
    provider.generate.return_value = GeminiResponse(
        model="gemini-3.5-flash-lite",
        text="A decorator wraps a function to extend its behavior.",
        usage=GeminiUsage(input_tokens=100, output_tokens=50, total_tokens=150),
        finish_reason="STOP",
        latency_ms=215.4,
    )
    service = _build_service(provider, _simple_plan())
    res = await service.execute_task(task="Explain Python decorators.")

    assert res.execution_status == "completed"
    assert res.selected_model == "gemini-3.5-flash-lite"
    assert res.usage.input_tokens == 100
    assert res.usage.output_tokens == 50
    assert res.actual_cost is not None
    assert res.actual_cost > 0
    assert res.latency_ms == 215.4
    assert len(res.attempts) == 1
    assert len(service.list_recent_executions()) == 1


@pytest.mark.asyncio
async def test_execute_task_returns_null_actual_cost_when_usage_missing():
    provider = AsyncMock()
    provider.generate.return_value = GeminiResponse(
        model="gemini-3.5-flash-lite",
        text="Response without usage metadata.",
        usage=GeminiUsage(),
        finish_reason="STOP",
        latency_ms=180.0,
    )
    service = _build_service(provider, _simple_plan())
    res = await service.execute_task(task="Explain Python decorators.")

    assert res.actual_cost is None
    assert "unavailable" in (res.actual_cost_note or "").lower()


@pytest.mark.asyncio
async def test_execute_task_bounded_fallback_on_rate_limit():
    provider = AsyncMock()
    provider.generate.side_effect = [
        GeminiRateLimitError("429 quota exceeded on flash-lite"),
        GeminiResponse(
            model="gemini-3.5-flash",
            text="Fallback succeeded on gemini-3.5-flash.",
            usage=GeminiUsage(input_tokens=120, output_tokens=80, total_tokens=200),
            finish_reason="STOP",
            latency_ms=340.0,
        ),
    ]
    service = _build_service(provider, _simple_plan())
    res = await service.execute_task(task="Explain Python decorators.")

    assert res.selected_model == "gemini-3.5-flash"
    assert res.execution_status == "completed"
    assert len(res.attempts) == 2
    assert res.attempts[0].status == "failed"
    assert res.attempts[0].model_id == "gemini-3.5-flash-lite"
    assert res.attempts[1].status == "completed"
    assert res.attempts[1].model_id == "gemini-3.5-flash"


@pytest.mark.asyncio
async def test_execute_task_does_not_retry_auth_failure():
    provider = AsyncMock()
    provider.generate.side_effect = GeminiAuthenticationError("Invalid API key")
    service = _build_service(provider, _simple_plan())

    with pytest.raises(ExecutionError) as exc_info:
        await service.execute_task(task="Explain Python decorators.")
    assert exc_info.value.status_code == 401
    assert len(exc_info.value.attempts) == 1
    assert provider.generate.call_count == 1


def test_execute_task_endpoint():
    provider = AsyncMock()
    provider.generate.return_value = GeminiResponse(
        model="gemini-3.5-flash-lite",
        text="def add(a, b): return a + b",
        usage=GeminiUsage(input_tokens=50, output_tokens=20, total_tokens=70),
        finish_reason="STOP",
        latency_ms=110.0,
    )
    service = _build_service(provider, _simple_plan())
    app.dependency_overrides[get_execution_service] = lambda: service
    try:
        client = TestClient(app)
        resp = client.post("/api/execute-task", json={"task": "Explain Python decorators."})
        assert resp.status_code == 200
        body = resp.json()
        assert body["execution_status"] == "completed"
        assert body["selected_model"] == "gemini-3.5-flash-lite"
        assert body["usage"]["input_tokens"] == 50
    finally:
        app.dependency_overrides.clear()
