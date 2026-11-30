from __future__ import annotations

import asyncio
import logging
import time
import uuid
from typing import Any, AsyncIterator, Sequence

import httpx
from google import genai
from google.genai import errors as genai_errors
from google.genai import types
from pydantic import BaseModel, Field

from app.config import Settings, get_settings

logger = logging.getLogger(__name__)


# ---------------------------------------------------------------------------
# Custom Provider Exceptions
# ---------------------------------------------------------------------------


class GeminiProviderError(Exception):
    """Base error raised by the Google Gemini provider."""

    def __init__(
        self,
        message: str,
        *,
        status_code: int = 502,
        error_code: str = "gemini_provider_error",
        retryable: bool = False,
    ) -> None:
        super().__init__(message)
        self.message = message
        self.status_code = status_code
        self.error_code = error_code
        self.retryable = retryable


class GeminiConfigError(GeminiProviderError):
    """Raised when GEMINI_API_KEY is missing or unconfigured."""

    def __init__(self, message: str = "GEMINI_API_KEY is not configured.") -> None:
        super().__init__(
            message,
            status_code=503,
            error_code="gemini_not_configured",
            retryable=False,
        )


class GeminiAuthenticationError(GeminiProviderError):
    """Raised when Gemini rejects the API key (401/403)."""

    def __init__(self, message: str = "Gemini API authentication failed.") -> None:
        super().__init__(
            message,
            status_code=401,
            error_code="gemini_auth_failed",
            retryable=False,
        )


class GeminiRateLimitError(GeminiProviderError):
    """Raised when Gemini rate limit or quota is exceeded (429)."""

    def __init__(self, message: str = "Gemini API quota or rate limit exceeded.") -> None:
        super().__init__(
            message,
            status_code=429,
            error_code="gemini_rate_limited",
            retryable=True,
        )


class GeminiModelNotFoundError(GeminiProviderError):
    """Raised when the requested Gemini model is not found or inaccessible."""

    def __init__(self, message: str = "Requested Gemini model is unavailable.") -> None:
        super().__init__(
            message,
            status_code=404,
            error_code="gemini_model_not_found",
            retryable=False,
        )


class GeminiTimeoutError(GeminiProviderError):
    """Raised when a Gemini API call times out."""

    def __init__(self, message: str = "Gemini API request timed out.") -> None:
        super().__init__(
            message,
            status_code=504,
            error_code="gemini_timeout",
            retryable=True,
        )


class GeminiNetworkError(GeminiProviderError):
    """Raised when a network or transport error occurs reaching Gemini."""

    def __init__(self, message: str = "Network error communicating with Gemini API.") -> None:
        super().__init__(
            message,
            status_code=502,
            error_code="gemini_network_error",
            retryable=True,
        )


class GeminiInvalidResponseError(GeminiProviderError):
    """Raised when Gemini returns an empty, blocked, or invalid response."""

    def __init__(self, message: str = "Gemini returned an invalid or empty response.") -> None:
        super().__init__(
            message,
            status_code=502,
            error_code="gemini_invalid_response",
            retryable=False,
        )


# ---------------------------------------------------------------------------
# Normalized Response & Status Schemas
# ---------------------------------------------------------------------------


class GeminiUsage(BaseModel):
    input_tokens: int | None = None
    output_tokens: int | None = None
    total_tokens: int | None = None
    thoughts_tokens: int | None = None


class GeminiToolCall(BaseModel):
    id: str = Field(default_factory=lambda: f"call_{uuid.uuid4().hex[:12]}")
    name: str
    arguments: dict[str, Any] = Field(default_factory=dict)


class GeminiResponse(BaseModel):
    model: str
    text: str
    usage: GeminiUsage = Field(default_factory=GeminiUsage)
    finish_reason: str | None = None
    latency_ms: float
    tool_calls: list[GeminiToolCall] = Field(default_factory=list)
    raw_metadata: dict[str, Any] = Field(default_factory=dict)


class GeminiStreamChunk(BaseModel):
    model: str
    delta_text: str = ""
    finish_reason: str | None = None
    usage: GeminiUsage | None = None
    tool_calls: list[GeminiToolCall] = Field(default_factory=list)


class ProviderModelStatus(BaseModel):
    model_id: str
    available: bool | None = None
    verified_via_api: bool = False
    supported_actions: list[str] = Field(default_factory=list)
    input_token_limit: int | None = None
    output_token_limit: int | None = None
    note: str | None = None


class ProviderStatusResponse(BaseModel):
    provider: str = "google-gemini"
    sdk: str = "google-genai"
    configured: bool
    connected: bool
    status: str
    error: str | None = None
    configured_models: list[str] = Field(default_factory=list)
    models: list[ProviderModelStatus] = Field(default_factory=list)


# ---------------------------------------------------------------------------
# Gemini Provider Implementation
# ---------------------------------------------------------------------------


def _normalize_model_id(raw_name: str) -> str:
    """Strip leading 'models/' prefix returned by Google's models.list API."""
    if raw_name.startswith("models/"):
        return raw_name[len("models/") :]
    return raw_name


def _extract_usage(response: Any) -> GeminiUsage:
    usage_meta = getattr(response, "usage_metadata", None)
    if usage_meta is None:
        return GeminiUsage()

    input_tokens = getattr(usage_meta, "prompt_token_count", None)
    output_tokens = getattr(usage_meta, "candidates_token_count", None)
    total_tokens = getattr(usage_meta, "total_token_count", None)
    thoughts_tokens = getattr(usage_meta, "thoughts_token_count", None)

    return GeminiUsage(
        input_tokens=int(input_tokens) if input_tokens is not None else None,
        output_tokens=int(output_tokens) if output_tokens is not None else None,
        total_tokens=int(total_tokens) if total_tokens is not None else None,
        thoughts_tokens=int(thoughts_tokens) if thoughts_tokens is not None else None,
    )


def _extract_tool_calls(response: Any) -> list[GeminiToolCall]:
    calls: list[GeminiToolCall] = []
    function_calls = getattr(response, "function_calls", None)
    if function_calls:
        for fc in function_calls:
            name = getattr(fc, "name", None)
            if not name:
                continue
            args = getattr(fc, "args", None) or {}
            fc_id = getattr(fc, "id", None) or f"call_{uuid.uuid4().hex[:12]}"
            calls.append(
                GeminiToolCall(
                    id=str(fc_id),
                    name=str(name),
                    arguments=dict(args) if isinstance(args, dict) else {"value": args},
                )
            )
    return calls


def _extract_finish_reason(response: Any) -> str | None:
    candidates = getattr(response, "candidates", None)
    if not candidates:
        return None
    finish_reason = getattr(candidates[0], "finish_reason", None)
    if finish_reason is None:
        return None
    return str(getattr(finish_reason, "value", finish_reason))


def _extract_text(response: Any) -> str:
    """Safely extract text from a Gemini response without failing on function-call-only responses."""
    try:
        text = getattr(response, "text", None)
        if isinstance(text, str):
            return text
    except ValueError:
        # google-genai can raise ValueError on .text when parts contain only function calls
        pass

    candidates = getattr(response, "candidates", None)
    if not candidates:
        return ""

    content = getattr(candidates[0], "content", None)
    parts = getattr(content, "parts", None) if content else None
    if not parts:
        return ""

    collected: list[str] = []
    for part in parts:
        part_text = getattr(part, "text", None)
        if isinstance(part_text, str):
            collected.append(part_text)
    return "".join(collected)


def _classify_api_error(exc: Exception) -> GeminiProviderError:
    """Map google-genai and transport exceptions to structured provider errors."""
    if isinstance(exc, GeminiProviderError):
        return exc

    if isinstance(exc, (asyncio.TimeoutError, TimeoutError, httpx.TimeoutException)):
        return GeminiTimeoutError("Request to Google Gemini timed out.")

    if isinstance(exc, (httpx.ConnectError, httpx.NetworkError, ConnectionError, OSError)):
        return GeminiNetworkError("Unable to reach Google Gemini API due to a network error.")

    if isinstance(exc, genai_errors.APIError):
        code = getattr(exc, "code", None)
        status = str(getattr(exc, "status", "") or "").upper()
        raw_msg = str(getattr(exc, "message", "") or str(exc))
        lower_msg = raw_msg.lower()

        if code in (401, 403) or status in ("UNAUTHENTICATED", "PERMISSION_DENIED") or "api key" in lower_msg:
            return GeminiAuthenticationError(
                "Gemini API authentication failed. Verify that GEMINI_API_KEY is valid and has access."
            )
        if code == 429 or status == "RESOURCE_EXHAUSTED" or "quota" in lower_msg or "rate limit" in lower_msg:
            return GeminiRateLimitError(
                "Gemini API rate limit or quota exceeded. Try again later or route to another eligible model."
            )
        if code == 404 or status == "NOT_FOUND":
            return GeminiModelNotFoundError(
                "The requested Gemini model was not found or is not accessible with this API key."
            )
        if code in (408, 504) or status == "DEADLINE_EXCEEDED":
            return GeminiTimeoutError("Google Gemini API deadline exceeded.")
        if code and code >= 500:
            return GeminiProviderError(
                f"Google Gemini service error (HTTP {code}).",
                status_code=502,
                error_code="gemini_server_error",
                retryable=True,
            )

        return GeminiProviderError(
            f"Google Gemini API request failed (status={code or 'unknown'}).",
            status_code=code if isinstance(code, int) and 400 <= code < 600 else 502,
            error_code="gemini_api_error",
            retryable=False,
        )

    return GeminiProviderError(
        f"Unexpected Gemini provider failure: {exc.__class__.__name__}.",
        status_code=502,
        error_code="gemini_unexpected_error",
        retryable=False,
    )


class GeminiProvider:
    """Official Google Gemini API provider powered exclusively by google-genai."""

    def __init__(
        self,
        settings: Settings | None = None,
        client: genai.Client | None = None,
    ) -> None:
        self._settings = settings or get_settings()
        self._client = client

    @property
    def is_configured(self) -> bool:
        if self._client is not None:
            return True
        return self._settings.gemini_configured

    @property
    def configured_models(self) -> list[str]:
        return self._settings.configured_model_list

    def _get_client(self) -> genai.Client:
        if self._client is not None:
            return self._client

        if not self._settings.gemini_configured:
            raise GeminiConfigError(
                "GEMINI_API_KEY is not configured. Set GEMINI_API_KEY in backend/.env or environment variables."
            )

        timeout_ms = int(self._settings.default_timeout_seconds * 1000)
        self._client = genai.Client(
            api_key=self._settings.gemini_api_key.strip(),  # type: ignore[union-attr]
            http_options=types.HttpOptions(timeout=timeout_ms),
        )
        return self._client

    def _build_config(
        self,
        *,
        system_instruction: str | None = None,
        temperature: float | None = None,
        max_output_tokens: int | None = None,
        response_mime_type: str | None = None,
        response_schema: Any | None = None,
        tools: Sequence[Any] | None = None,
    ) -> types.GenerateContentConfig | None:
        kwargs: dict[str, Any] = {}
        if system_instruction is not None:
            kwargs["system_instruction"] = system_instruction
        if temperature is not None:
            kwargs["temperature"] = temperature
        if max_output_tokens is not None:
            kwargs["max_output_tokens"] = max_output_tokens
        if response_mime_type is not None:
            kwargs["response_mime_type"] = response_mime_type
        if response_schema is not None:
            kwargs["response_schema"] = response_schema
        if tools:
            kwargs["tools"] = list(tools)

        if not kwargs:
            return None
        return types.GenerateContentConfig(**kwargs)

    async def generate(
        self,
        *,
        model: str,
        contents: Any,
        system_instruction: str | None = None,
        temperature: float | None = None,
        max_output_tokens: int | None = None,
        response_mime_type: str | None = None,
        response_schema: Any | None = None,
        tools: Sequence[Any] | None = None,
        timeout_seconds: float | None = None,
    ) -> GeminiResponse:
        """Send a non-streaming request to Google Gemini and return a normalized response."""
        client = self._get_client()
        config = self._build_config(
            system_instruction=system_instruction,
            temperature=temperature,
            max_output_tokens=max_output_tokens,
            response_mime_type=response_mime_type,
            response_schema=response_schema,
            tools=tools,
        )
        effective_timeout = timeout_seconds or self._settings.default_timeout_seconds

        start = time.perf_counter()
        try:
            raw_response = await asyncio.wait_for(
                asyncio.to_thread(
                    client.models.generate_content,
                    model=model,
                    contents=contents,
                    config=config,
                ),
                timeout=effective_timeout,
            )
        except Exception as exc:
            raise _classify_api_error(exc) from exc

        latency_ms = round((time.perf_counter() - start) * 1000.0, 2)

        if raw_response is None:
            raise GeminiInvalidResponseError("Gemini returned an empty response object.")

        candidates = getattr(raw_response, "candidates", None)
        text = _extract_text(raw_response)
        tool_calls = _extract_tool_calls(raw_response)
        finish_reason = _extract_finish_reason(raw_response)
        usage = _extract_usage(raw_response)

        if not text and not tool_calls:
            prompt_feedback = getattr(raw_response, "prompt_feedback", None)
            block_reason = getattr(prompt_feedback, "block_reason", None) if prompt_feedback else None
            if block_reason:
                raise GeminiInvalidResponseError(
                    f"Gemini blocked the request (reason: {block_reason})."
                )
            if not candidates:
                raise GeminiInvalidResponseError("Gemini returned no candidates.")
            raise GeminiInvalidResponseError(
                f"Gemini returned an empty response (finish_reason={finish_reason})."
            )

        return GeminiResponse(
            model=model,
            text=text,
            usage=usage,
            finish_reason=finish_reason,
            latency_ms=latency_ms,
            tool_calls=tool_calls,
            raw_metadata={
                "model_version": getattr(raw_response, "model_version", None),
                "response_id": getattr(raw_response, "response_id", None),
            },
        )

    async def generate_stream(
        self,
        *,
        model: str,
        contents: Any,
        system_instruction: str | None = None,
        temperature: float | None = None,
        max_output_tokens: int | None = None,
        tools: Sequence[Any] | None = None,
        timeout_seconds: float | None = None,
    ) -> AsyncIterator[GeminiStreamChunk]:
        """Stream chunks from Google Gemini asynchronously."""
        client = self._get_client()
        config = self._build_config(
            system_instruction=system_instruction,
            temperature=temperature,
            max_output_tokens=max_output_tokens,
            tools=tools,
        )
        effective_timeout = timeout_seconds or self._settings.default_timeout_seconds

        try:
            stream_iter = await asyncio.wait_for(
                asyncio.to_thread(
                    client.models.generate_content_stream,
                    model=model,
                    contents=contents,
                    config=config,
                ),
                timeout=effective_timeout,
            )
        except Exception as exc:
            raise _classify_api_error(exc) from exc

        def _next_chunk(iterator: Any) -> tuple[bool, Any]:
            try:
                return True, next(iterator)
            except StopIteration:
                return False, None

        iterator = iter(stream_iter)
        while True:
            try:
                has_item, chunk = await asyncio.wait_for(
                    asyncio.to_thread(_next_chunk, iterator),
                    timeout=effective_timeout,
                )
            except Exception as exc:
                raise _classify_api_error(exc) from exc

            if not has_item:
                break

            delta_text = _extract_text(chunk)
            tool_calls = _extract_tool_calls(chunk)
            finish_reason = _extract_finish_reason(chunk)
            usage = _extract_usage(chunk) if getattr(chunk, "usage_metadata", None) is not None else None

            yield GeminiStreamChunk(
                model=model,
                delta_text=delta_text,
                finish_reason=finish_reason,
                usage=usage,
                tool_calls=tool_calls,
            )

    async def list_api_models(self, timeout_seconds: float | None = None) -> dict[str, Any]:
        """List models accessible to the configured GEMINI_API_KEY."""
        client = self._get_client()
        effective_timeout = timeout_seconds or min(self._settings.default_timeout_seconds, 20.0)

        def _fetch_models() -> dict[str, Any]:
            result: dict[str, Any] = {}
            for m in client.models.list():
                raw_name = getattr(m, "name", "")
                if not raw_name:
                    continue
                model_id = _normalize_model_id(raw_name)
                result[model_id] = m
            return result

        try:
            return await asyncio.wait_for(asyncio.to_thread(_fetch_models), timeout=effective_timeout)
        except Exception as exc:
            raise _classify_api_error(exc) from exc

    async def check_connectivity(self) -> ProviderStatusResponse:
        """Verify Gemini connectivity and report actual availability of configured models."""
        configured_ids = self.configured_models

        if not self.is_configured:
            return ProviderStatusResponse(
                configured=False,
                connected=False,
                status="not_configured",
                error="GEMINI_API_KEY is not configured. Set GEMINI_API_KEY in backend/.env to connect.",
                configured_models=configured_ids,
                models=[
                    ProviderModelStatus(
                        model_id=mid,
                        available=None,
                        verified_via_api=False,
                        note="Availability unknown because GEMINI_API_KEY is not configured.",
                    )
                    for mid in configured_ids
                ],
            )

        try:
            api_models = await self.list_api_models()
        except GeminiProviderError as exc:
            logger.warning("Gemini connectivity check failed: %s", exc.error_code)
            return ProviderStatusResponse(
                configured=True,
                connected=False,
                status=exc.error_code,
                error=exc.message,
                configured_models=configured_ids,
                models=[
                    ProviderModelStatus(
                        model_id=mid,
                        available=False,
                        verified_via_api=False,
                        note=f"Could not verify model availability: {exc.message}",
                    )
                    for mid in configured_ids
                ],
            )

        statuses: list[ProviderModelStatus] = []
        for mid in configured_ids:
            api_model = api_models.get(mid)
            if api_model is not None:
                actions = list(getattr(api_model, "supported_actions", None) or [])
                statuses.append(
                    ProviderModelStatus(
                        model_id=mid,
                        available=True,
                        verified_via_api=True,
                        supported_actions=[str(a) for a in actions],
                        input_token_limit=getattr(api_model, "input_token_limit", None),
                        output_token_limit=getattr(api_model, "output_token_limit", None),
                        note="Verified available via Gemini API models.list().",
                    )
                )
            else:
                statuses.append(
                    ProviderModelStatus(
                        model_id=mid,
                        available=False,
                        verified_via_api=True,
                        note="Not listed as available for this GEMINI_API_KEY.",
                    )
                )

        return ProviderStatusResponse(
            configured=True,
            connected=True,
            status="connected",
            error=None,
            configured_models=configured_ids,
            models=statuses,
        )


_default_provider: GeminiProvider | None = None


def get_gemini_provider() -> GeminiProvider:
    global _default_provider
    if _default_provider is None:
        _default_provider = GeminiProvider()
    return _default_provider
