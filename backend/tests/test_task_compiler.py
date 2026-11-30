import json
from unittest.mock import AsyncMock

import pytest
from fastapi.testclient import TestClient

from app.config import Settings
from app.main import app
from app.providers.gemini_provider import GeminiResponse, GeminiUsage
from app.schemas.task_plan import TaskExecutionPlan
from app.services.task_compiler import (
    TaskCompilationError,
    TaskCompilerService,
    get_task_compiler,
)

FIVE_DIVERSE_TASKS = [
    (
        "Explain what list comprehension does in Python.",
        {
            "task_type": "code_explanation",
            "programming_language": "Python",
            "framework": None,
            "complexity_score": 1,
            "reasoning_required": "low",
            "context_required": "low",
            "risk_level": "low",
            "required_capabilities": ["code_explanation"],
            "estimated_input_tokens": 120,
            "estimated_output_tokens": 250,
            "explanation": "Simple syntax explanation requiring minimal reasoning.",
        },
    ),
    (
        "Write pytest unit tests for a date-formatting utility function.",
        {
            "task_type": "testing",
            "programming_language": "Python",
            "framework": "pytest",
            "complexity_score": 3,
            "reasoning_required": "low",
            "context_required": "low",
            "risk_level": "low",
            "required_capabilities": ["code_generation", "testing"],
            "estimated_input_tokens": 400,
            "estimated_output_tokens": 600,
            "explanation": "Focused unit test generation for a small utility.",
        },
    ),
    (
        "Create a React registration component with client-side validation and error states.",
        {
            "task_type": "frontend_development",
            "programming_language": "JavaScript",
            "framework": "React",
            "complexity_score": 5,
            "reasoning_required": "medium",
            "context_required": "medium",
            "risk_level": "low",
            "required_capabilities": ["code_generation", "refactoring"],
            "estimated_input_tokens": 900,
            "estimated_output_tokens": 1500,
            "explanation": "Standard frontend component with form state and validation logic.",
        },
    ),
    (
        "Debug a race condition in an async FastAPI background task updating PostgreSQL rows.",
        {
            "task_type": "debugging",
            "programming_language": "Python",
            "framework": "FastAPI",
            "complexity_score": 7,
            "reasoning_required": "high",
            "context_required": "medium",
            "risk_level": "medium",
            "required_capabilities": ["debugging", "structured_reasoning"],
            "estimated_input_tokens": 2500,
            "estimated_output_tokens": 1800,
            "explanation": "Concurrency bug requires careful transaction isolation analysis.",
        },
    ),
    (
        "Design a multi-tenant FastAPI authentication system with JWT rotation, RBAC, and audit logging.",
        {
            "task_type": "backend_development",
            "programming_language": "Python",
            "framework": "FastAPI",
            "complexity_score": 9,
            "reasoning_required": "high",
            "context_required": "high",
            "risk_level": "high",
            "required_capabilities": ["code_generation", "architecture", "security_analysis"],
            "estimated_input_tokens": 4500,
            "estimated_output_tokens": 4000,
            "explanation": "Security-critical multi-tenant auth architecture with RBAC and token rotation.",
        },
    ),
]


@pytest.mark.asyncio
@pytest.mark.parametrize("task_text,expected_plan", FIVE_DIVERSE_TASKS)
async def test_task_compiler_five_complexity_levels(task_text, expected_plan):
    mock_provider = AsyncMock()
    mock_provider.generate.return_value = GeminiResponse(
        model="gemini-2.5-flash-lite",
        text=json.dumps(expected_plan),
        usage=GeminiUsage(input_tokens=150, output_tokens=90, total_tokens=240),
        finish_reason="STOP",
        latency_ms=120.5,
    )
    compiler = TaskCompilerService(
        provider=mock_provider,
        settings=Settings(compiler_model="gemini-2.5-flash-lite", _env_file=None),
    )

    result = await compiler.analyze_task(task_text)
    assert isinstance(result.task_plan, TaskExecutionPlan)
    assert result.task_plan.complexity_score == expected_plan["complexity_score"]
    assert result.task_plan.task_type == expected_plan["task_type"]
    assert result.compiler_model == "gemini-2.5-flash-lite"
    assert result.usage.total_tokens == 240


@pytest.mark.asyncio
async def test_task_compiler_rejects_invalid_json():
    mock_provider = AsyncMock()
    mock_provider.generate.return_value = GeminiResponse(
        model="gemini-2.5-flash-lite",
        text="not valid json at all",
        usage=GeminiUsage(),
        latency_ms=50.0,
    )
    compiler = TaskCompilerService(provider=mock_provider, settings=Settings(_env_file=None))

    with pytest.raises(TaskCompilationError) as exc_info:
        await compiler.analyze_task("Build a REST API")
    assert exc_info.value.status_code == 502


@pytest.mark.asyncio
async def test_task_compiler_rejects_out_of_range_complexity_and_invalid_category():
    invalid_payload = {
        "task_type": "made_up_category",
        "programming_language": "Python",
        "framework": None,
        "complexity_score": 15,
        "reasoning_required": "extreme",
        "context_required": "low",
        "risk_level": "critical",
        "required_capabilities": ["code_generation"],
        "estimated_input_tokens": -10,
        "estimated_output_tokens": 0,
        "explanation": "Invalid fields.",
    }
    mock_provider = AsyncMock()
    mock_provider.generate.return_value = GeminiResponse(
        model="gemini-2.5-flash-lite",
        text=json.dumps(invalid_payload),
        usage=GeminiUsage(),
        latency_ms=42.0,
    )
    compiler = TaskCompilerService(provider=mock_provider, settings=Settings(_env_file=None))

    with pytest.raises(TaskCompilationError) as exc_info:
        await compiler.analyze_task("Build a REST API")
    assert exc_info.value.status_code == 502
    assert "validation" in exc_info.value.message.lower()


def test_analyze_task_endpoint():
    mock_provider = AsyncMock()
    mock_provider.generate.return_value = GeminiResponse(
        model="gemini-2.5-flash-lite",
        text=json.dumps(FIVE_DIVERSE_TASKS[2][1]),
        usage=GeminiUsage(input_tokens=110, output_tokens=80, total_tokens=190),
        latency_ms=95.0,
    )
    compiler = TaskCompilerService(provider=mock_provider, settings=Settings(_env_file=None))
    app.dependency_overrides[get_task_compiler] = lambda: compiler
    try:
        client = TestClient(app)
        resp = client.post("/api/analyze-task", json={"task": FIVE_DIVERSE_TASKS[2][0]})
        assert resp.status_code == 200
        body = resp.json()
        assert body["success"] is True
        assert body["task_plan"]["task_type"] == "frontend_development"
        assert body["task_plan"]["complexity_score"] == 5
        assert body["compiler_usage"]["total_tokens"] == 190
    finally:
        app.dependency_overrides.clear()
