import json
from unittest.mock import AsyncMock

from fastapi.testclient import TestClient

from app.config import Settings, get_settings
from app.core.security import RateLimiter, get_rate_limiter
from app.main import app
from app.providers.gemini_provider import (
    GeminiResponse,
    GeminiStreamChunk,
    GeminiToolCall,
    GeminiUsage,
    get_gemini_provider,
)
from app.routing.model_registry import ModelRegistry, get_model_registry
from app.routing.router import RoutingEngine, get_routing_engine
from app.schemas.task_plan import TaskExecutionPlan
from app.services.execution_service import ExecutionService, get_execution_service
from app.services.task_compiler import CompilationResult, get_task_compiler


def _setup_gateway_overrides(
    *,
    provider_mock,
    api_key: str | None = "mp-secret-test-key",
    rate_limit: int = 60,
):
    settings = Settings(
        modelpilot_api_key=api_key,
        configured_gemini_models="gemini-3.5-flash-lite,gemini-3.5-flash,gemini-3.1-pro-preview",
        rate_limit_requests_per_minute=rate_limit,
        _env_file=None,
    )
    registry = ModelRegistry(settings=settings)
    router = RoutingEngine(registry=registry)
    limiter = RateLimiter(max_requests_per_minute=rate_limit)
    compiler_mock = AsyncMock()
    compiler_mock.analyze_task.return_value = CompilationResult(
        task_plan=TaskExecutionPlan(
            task_type="code_generation",
            programming_language="Python",
            framework="FastAPI",
            complexity_score=3,
            reasoning_required="low",
            context_required="low",
            risk_level="low",
            required_capabilities=["code_generation", "tool_use"],
            estimated_input_tokens=300,
            estimated_output_tokens=400,
            explanation="Standard FastAPI endpoint generation.",
        ),
        compiler_model="gemini-3.5-flash-lite",
        usage=GeminiUsage(input_tokens=70, output_tokens=50, total_tokens=120),
        latency_ms=80.0,
    )
    exec_service = ExecutionService(
        provider=provider_mock,
        compiler=compiler_mock,
        routing_engine=router,
        registry=registry,
    )
    app.dependency_overrides[get_settings] = lambda: settings
    app.dependency_overrides[get_rate_limiter] = lambda: limiter
    app.dependency_overrides[get_gemini_provider] = lambda: provider_mock
    app.dependency_overrides[get_task_compiler] = lambda: compiler_mock
    app.dependency_overrides[get_routing_engine] = lambda: router
    app.dependency_overrides[get_model_registry] = lambda: registry
    app.dependency_overrides[get_execution_service] = lambda: exec_service
    return exec_service


def test_gateway_auth_rejects_missing_and_invalid_key():
    provider = AsyncMock()
    _setup_gateway_overrides(provider_mock=provider, api_key="mp-valid-key")
    try:
        client = TestClient(app)
        payload = {"model": "modelpilot/auto", "messages": [{"role": "user", "content": "Hi"}]}

        r_missing = client.post("/v1/chat/completions", json=payload)
        assert r_missing.status_code == 401

        r_wrong = client.post(
            "/v1/chat/completions",
            json=payload,
            headers={"Authorization": "Bearer wrong-key"},
        )
        assert r_wrong.status_code == 401
    finally:
        app.dependency_overrides.clear()


def test_gateway_rejects_unknown_model_alias():
    provider = AsyncMock()
    _setup_gateway_overrides(provider_mock=provider, api_key="mp-valid-key")
    try:
        client = TestClient(app)
        resp = client.post(
            "/v1/chat/completions",
            json={"model": "gpt-4o", "messages": [{"role": "user", "content": "Hello"}]},
            headers={"Authorization": "Bearer mp-valid-key"},
        )
        assert resp.status_code == 400
    finally:
        app.dependency_overrides.clear()


def test_gateway_non_streaming_chat_completion():
    provider = AsyncMock()
    provider.generate.return_value = GeminiResponse(
        model="gemini-3.5-flash-lite",
        text="Here is your FastAPI endpoint.",
        usage=GeminiUsage(input_tokens=40, output_tokens=20, total_tokens=60),
        finish_reason="STOP",
        latency_ms=145.0,
    )
    exec_service = _setup_gateway_overrides(provider_mock=provider, api_key="mp-valid-key")
    try:
        client = TestClient(app)
        resp = client.post(
            "/v1/chat/completions",
            json={
                "model": "modelpilot/auto",
                "messages": [
                    {"role": "system", "content": "Be concise."},
                    {"role": "user", "content": "Create a FastAPI health endpoint."},
                ],
                "stream": False,
            },
            headers={"Authorization": "Bearer mp-valid-key"},
        )
        assert resp.status_code == 200
        body = resp.json()
        assert body["object"] == "chat.completion"
        assert body["model"] == "gemini-3.5-flash-lite"
        assert body["choices"][0]["message"]["content"] == "Here is your FastAPI endpoint."
        assert body["choices"][0]["finish_reason"] == "stop"
        assert body["usage"]["total_tokens"] == 60
        assert body["modelpilot"]["selected_model"] == "gemini-3.5-flash-lite"
        assert len(exec_service.list_recent_executions()) == 1
    finally:
        app.dependency_overrides.clear()


def test_gateway_streaming_sse():
    class FakeStreamProvider:
        async def generate_stream(self, **kwargs):
            yield GeminiStreamChunk(model="gemini-3.5-flash-lite", delta_text="Hello ")
            yield GeminiStreamChunk(
                model="gemini-3.5-flash-lite",
                delta_text="Gemini!",
                finish_reason="STOP",
                usage=GeminiUsage(input_tokens=15, output_tokens=5, total_tokens=20),
            )

    _setup_gateway_overrides(provider_mock=FakeStreamProvider(), api_key="mp-valid-key")
    try:
        client = TestClient(app)
        resp = client.post(
            "/v1/chat/completions",
            json={
                "model": "modelpilot/auto",
                "messages": [{"role": "user", "content": "Say hello"}],
                "stream": True,
            },
            headers={"Authorization": "Bearer mp-valid-key"},
        )
        assert resp.status_code == 200
        assert "text/event-stream" in resp.headers["content-type"]
        lines = [line for line in resp.text.splitlines() if line.startswith("data: ")]
        assert lines[-1] == "data: [DONE]"
        chunks = [json.loads(line[6:]) for line in lines[:-1]]
        text = "".join(c["choices"][0]["delta"].get("content", "") for c in chunks)
        assert text == "Hello Gemini!"
        assert chunks[-1]["choices"][0]["finish_reason"] == "stop"
    finally:
        app.dependency_overrides.clear()


def test_gateway_tool_calling():
    provider = AsyncMock()
    provider.generate.return_value = GeminiResponse(
        model="gemini-3.5-flash-lite",
        text="",
        usage=GeminiUsage(input_tokens=60, output_tokens=25, total_tokens=85),
        finish_reason="STOP",
        latency_ms=130.0,
        tool_calls=[
            GeminiToolCall(
                id="call_read_1",
                name="read_file",
                arguments={"path": "app/main.py"},
            )
        ],
    )
    _setup_gateway_overrides(provider_mock=provider, api_key="mp-valid-key")
    try:
        client = TestClient(app)
        resp = client.post(
            "/v1/chat/completions",
            json={
                "model": "modelpilot/auto",
                "messages": [{"role": "user", "content": "Read app/main.py"}],
                "tools": [
                    {
                        "type": "function",
                        "function": {
                            "name": "read_file",
                            "description": "Read a workspace file",
                            "parameters": {
                                "type": "object",
                                "properties": {"path": {"type": "string"}},
                                "required": ["path"],
                            },
                        },
                    }
                ],
            },
            headers={"Authorization": "Bearer mp-valid-key"},
        )
        assert resp.status_code == 200
        body = resp.json()
        assert body["choices"][0]["finish_reason"] == "tool_calls"
        tcs = body["choices"][0]["message"]["tool_calls"]
        assert len(tcs) == 1
        assert tcs[0]["function"]["name"] == "read_file"
        assert json.loads(tcs[0]["function"]["arguments"]) == {"path": "app/main.py"}
    finally:
        app.dependency_overrides.clear()


def test_gateway_rate_limiting():
    provider = AsyncMock()
    provider.generate.return_value = GeminiResponse(
        model="gemini-3.5-flash-lite",
        text="ok",
        usage=GeminiUsage(input_tokens=10, output_tokens=2, total_tokens=12),
        finish_reason="STOP",
        latency_ms=50.0,
    )
    _setup_gateway_overrides(provider_mock=provider, api_key="mp-valid-key", rate_limit=2)
    try:
        client = TestClient(app)
        payload = {"model": "gemini-3.5-flash-lite", "messages": [{"role": "user", "content": "Hi"}]}
        headers = {"Authorization": "Bearer mp-valid-key"}
        assert client.post("/v1/chat/completions", json=payload, headers=headers).status_code == 200
        assert client.post("/v1/chat/completions", json=payload, headers=headers).status_code == 200
        assert client.post("/v1/chat/completions", json=payload, headers=headers).status_code == 429
    finally:
        app.dependency_overrides.clear()
