import asyncio
import os
from types import SimpleNamespace
from unittest.mock import MagicMock

import httpx
import pytest
from fastapi.testclient import TestClient
from google.genai import errors as genai_errors

from app.config import Settings
from app.main import app
from app.providers.gemini_provider import (
    GeminiAuthenticationError,
    GeminiConfigError,
    GeminiInvalidResponseError,
    GeminiModelNotFoundError,
    GeminiNetworkError,
    GeminiProvider,
    GeminiRateLimitError,
    GeminiTimeoutError,
    get_gemini_provider,
)


def _make_fake_response(
    text: str = "def hello():\n    return 'world'",
    prompt_tokens: int = 12,
    candidate_tokens: int = 18,
    total_tokens: int = 30,
    finish_reason: str = "STOP",
    function_calls=None,
    prompt_feedback=None,
):
    candidate = SimpleNamespace(
        finish_reason=finish_reason,
        content=SimpleNamespace(parts=[SimpleNamespace(text=text)] if text else []),
    )
    usage = SimpleNamespace(
        prompt_token_count=prompt_tokens,
        candidates_token_count=candidate_tokens,
        total_token_count=total_tokens,
        thoughts_token_count=0,
    )
    return SimpleNamespace(
        text=text,
        candidates=[candidate],
        usage_metadata=usage,
        function_calls=function_calls or [],
        prompt_feedback=prompt_feedback,
        model_version="gemini-2.5-flash",
        response_id="resp_123",
    )


def _make_api_error(code: int, message: str, status: str = "") -> genai_errors.APIError:
    return genai_errors.APIError(
        code,
        {"error": {"code": code, "message": message, "status": status}},
    )


@pytest.mark.asyncio
async def test_unconfigured_provider_raises_config_error():
    settings = Settings(gemini_api_key=None, _env_file=None)
    provider = GeminiProvider(settings=settings)
    assert provider.is_configured is False

    with pytest.raises(GeminiConfigError) as exc_info:
        await provider.generate(model="gemini-2.5-flash", contents="Hello")
    assert exc_info.value.status_code == 503
    assert exc_info.value.retryable is False


@pytest.mark.asyncio
async def test_unconfigured_connectivity_never_pretends_connected():
    settings = Settings(gemini_api_key="your_gemini_api_key", _env_file=None)
    provider = GeminiProvider(settings=settings)

    status = await provider.check_connectivity()
    assert status.configured is False
    assert status.connected is False
    assert status.status == "not_configured"
    assert len(status.models) == len(settings.configured_model_list)
    assert all(m.available is None and m.verified_via_api is False for m in status.models)


@pytest.mark.asyncio
async def test_generate_normalized_response_and_usage():
    fake_client = MagicMock()
    fake_client.models.generate_content.return_value = _make_fake_response(
        text="print('ok')",
        prompt_tokens=25,
        candidate_tokens=10,
        total_tokens=35,
    )
    settings = Settings(gemini_api_key="test-key", _env_file=None)
    provider = GeminiProvider(settings=settings, client=fake_client)

    res = await provider.generate(
        model="gemini-2.5-flash",
        contents="Write hello world in Python",
        system_instruction="Be concise",
    )
    assert res.model == "gemini-2.5-flash"
    assert res.text == "print('ok')"
    assert res.usage.input_tokens == 25
    assert res.usage.output_tokens == 10
    assert res.usage.total_tokens == 35
    assert res.finish_reason == "STOP"
    assert res.latency_ms >= 0


@pytest.mark.asyncio
async def test_generate_extracts_tool_calls():
    fc = SimpleNamespace(id="call_abc", name="analyze_task", args={"task": "build API"})
    fake_client = MagicMock()
    fake_client.models.generate_content.return_value = _make_fake_response(
        text="",
        function_calls=[fc],
    )
    provider = GeminiProvider(settings=Settings(gemini_api_key="test-key", _env_file=None), client=fake_client)

    res = await provider.generate(model="gemini-2.5-flash", contents="Analyze this")
    assert len(res.tool_calls) == 1
    assert res.tool_calls[0].name == "analyze_task"
    assert res.tool_calls[0].arguments == {"task": "build API"}


@pytest.mark.asyncio
async def test_generate_stream_yields_chunks():
    chunks = [
        _make_fake_response(text="Hello ", finish_reason=None),
        _make_fake_response(text="world!", finish_reason="STOP", prompt_tokens=5, candidate_tokens=2, total_tokens=7),
    ]
    fake_client = MagicMock()
    fake_client.models.generate_content_stream.return_value = iter(chunks)
    provider = GeminiProvider(settings=Settings(gemini_api_key="test-key", _env_file=None), client=fake_client)

    collected = []
    async for chunk in provider.generate_stream(model="gemini-2.5-flash", contents="Say hi"):
        collected.append(chunk)

    assert len(collected) == 2
    assert "".join(c.delta_text for c in collected) == "Hello world!"
    assert collected[-1].finish_reason == "STOP"
    assert collected[-1].usage.total_tokens == 7


@pytest.mark.asyncio
async def test_error_mapping_auth_rate_limit_not_found_timeout_network_invalid():
    settings = Settings(gemini_api_key="test-key", _env_file=None)

    # 1. Auth error (401)
    client_auth = MagicMock()
    client_auth.models.generate_content.side_effect = _make_api_error(401, "API key not valid", "UNAUTHENTICATED")
    with pytest.raises(GeminiAuthenticationError):
        await GeminiProvider(settings=settings, client=client_auth).generate(model="gemini-2.5-flash", contents="hi")

    # 2. Rate limit (429)
    client_rl = MagicMock()
    client_rl.models.generate_content.side_effect = _make_api_error(429, "Quota exceeded", "RESOURCE_EXHAUSTED")
    with pytest.raises(GeminiRateLimitError) as rl_exc:
        await GeminiProvider(settings=settings, client=client_rl).generate(model="gemini-2.5-flash", contents="hi")
    assert rl_exc.value.retryable is True

    # 3. Model not found (404)
    client_404 = MagicMock()
    client_404.models.generate_content.side_effect = _make_api_error(404, "Model not found", "NOT_FOUND")
    with pytest.raises(GeminiModelNotFoundError):
        await GeminiProvider(settings=settings, client=client_404).generate(model="gemini-unknown", contents="hi")

    # 4. Timeout
    client_timeout = MagicMock()
    client_timeout.models.generate_content.side_effect = httpx.ReadTimeout("timed out")
    with pytest.raises(GeminiTimeoutError) as to_exc:
        await GeminiProvider(settings=settings, client=client_timeout).generate(model="gemini-2.5-flash", contents="hi")
    assert to_exc.value.retryable is True

    # 5. Network error
    client_net = MagicMock()
    client_net.models.generate_content.side_effect = httpx.ConnectError("DNS failure")
    with pytest.raises(GeminiNetworkError):
        await GeminiProvider(settings=settings, client=client_net).generate(model="gemini-2.5-flash", contents="hi")

    # 6. Invalid / blocked empty response
    client_empty = MagicMock()
    client_empty.models.generate_content.return_value = _make_fake_response(
        text="",
        prompt_feedback=SimpleNamespace(block_reason="SAFETY"),
    )
    with pytest.raises(GeminiInvalidResponseError):
        await GeminiProvider(settings=settings, client=client_empty).generate(model="gemini-2.5-flash", contents="hi")


@pytest.mark.asyncio
async def test_connectivity_check_with_verified_models():
    fake_models = [
        SimpleNamespace(
            name="models/gemini-2.5-flash-lite",
            supported_actions=["generateContent"],
            input_token_limit=1048576,
            output_token_limit=65536,
        ),
        SimpleNamespace(
            name="models/gemini-2.5-flash",
            supported_actions=["generateContent"],
            input_token_limit=1048576,
            output_token_limit=65536,
        ),
    ]
    fake_client = MagicMock()
    fake_client.models.list.return_value = iter(fake_models)
    settings = Settings(
        gemini_api_key="test-key",
        configured_gemini_models="gemini-2.5-flash-lite,gemini-2.5-flash,gemini-2.5-pro",
        _env_file=None,
    )
    provider = GeminiProvider(settings=settings, client=fake_client)

    status = await provider.check_connectivity()
    assert status.configured is True
    assert status.connected is True
    assert status.status == "connected"
    by_id = {m.model_id: m for m in status.models}
    assert by_id["gemini-2.5-flash-lite"].available is True
    assert by_id["gemini-2.5-flash"].available is True
    assert by_id["gemini-2.5-pro"].available is False
    assert by_id["gemini-2.5-pro"].verified_via_api is True


def test_api_providers_endpoint_unconfigured():
    unconfigured_provider = GeminiProvider(settings=Settings(gemini_api_key=None, _env_file=None))
    app.dependency_overrides[get_gemini_provider] = lambda: unconfigured_provider
    try:
        client = TestClient(app)
        response = client.get("/api/providers")
        assert response.status_code == 200
        data = response.json()
        assert data["provider"] == "google-gemini"
        assert data["sdk"] == "google-genai"
        assert data["configured"] is False
        assert data["connected"] is False
        assert data["status"] == "not_configured"
    finally:
        app.dependency_overrides.clear()


@pytest.mark.asyncio
async def test_live_gemini_connectivity_if_key_present():
    """Runs against the real Gemini API only when GEMINI_API_KEY is set in the environment."""
    api_key = os.getenv("GEMINI_API_KEY", "").strip()
    if not api_key or api_key == "your_gemini_api_key":
        pytest.skip("GEMINI_API_KEY is not set; skipping live Gemini connectivity test.")

    provider = GeminiProvider(settings=Settings(gemini_api_key=api_key, _env_file=None))
    status = await provider.check_connectivity()
    assert status.configured is True
    assert status.connected is True
