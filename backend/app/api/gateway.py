from __future__ import annotations

import json
import logging
import time
import uuid
from datetime import datetime, timezone
from typing import Any, AsyncIterator

from fastapi import APIRouter, Depends, HTTPException
from fastapi.responses import StreamingResponse
from google.genai import types
from pydantic import BaseModel, Field

from app.core.security import verify_modelpilot_api_key
from app.providers.gemini_provider import (
    GeminiProvider,
    GeminiProviderError,
    GeminiToolCall,
    GeminiUsage,
    get_gemini_provider,
)
from app.routing.model_registry import ModelRegistry, get_model_registry
from app.routing.router import (
    NoEligibleModelError,
    RoutingDecision,
    RoutingEngine,
    RoutingStrategy,
    get_routing_engine,
)
from app.schemas.task_plan import TaskExecutionPlan
from app.services.execution_service import (
    ExecutionAttempt,
    ExecutionResult,
    ExecutionService,
    ExecutionUsage,
    calculate_actual_cost,
    get_execution_service,
)
from app.services.task_compiler import (
    TaskCompilationError,
    TaskCompilerService,
    get_task_compiler,
)

logger = logging.getLogger(__name__)

router = APIRouter(tags=["openai-compatible-gateway"])

ALIAS_TO_STRATEGY: dict[str, RoutingStrategy] = {
    "modelpilot/auto": "auto",
    "modelpilot/economy": "economy",
    "modelpilot/balanced": "balanced",
    "modelpilot/reasoning": "reasoning",
}


# ---------------------------------------------------------------------------
# OpenAI-Compatible Request Schemas (Gemini-backed, zero OpenAI SDK)
# ---------------------------------------------------------------------------


class ChatMessage(BaseModel):
    role: str
    content: str | list[dict[str, Any]] | None = None
    name: str | None = None
    tool_call_id: str | None = None
    tool_calls: list[dict[str, Any]] | None = None


class ToolFunctionDef(BaseModel):
    name: str
    description: str | None = None
    parameters: dict[str, Any] | None = None


class ToolDefinition(BaseModel):
    type: str = "function"
    function: ToolFunctionDef


class ChatCompletionRequest(BaseModel):
    model: str = Field(default="modelpilot/auto")
    messages: list[ChatMessage] = Field(..., min_length=1)
    temperature: float | None = Field(default=None, ge=0.0, le=2.0)
    max_tokens: int | None = Field(default=None, ge=1, le=65_536)
    stream: bool = False
    tools: list[ToolDefinition] | None = None
    tool_choice: Any | None = None
    budget_usd: float | None = Field(default=None, ge=0.0)


# ---------------------------------------------------------------------------
# Message & Tool Conversion Helpers (OpenAI format -> Google Gemini format)
# ---------------------------------------------------------------------------


def _flatten_content(content: str | list[dict[str, Any]] | None) -> str:
    if content is None:
        return ""
    if isinstance(content, str):
        return content
    parts: list[str] = []
    for block in content:
        if isinstance(block, dict):
            if block.get("type") == "text" and isinstance(block.get("text"), str):
                parts.append(block["text"])
            elif isinstance(block.get("text"), str):
                parts.append(block["text"])
    return "\n".join(parts)


def _convert_messages_to_gemini(
    messages: list[ChatMessage],
) -> tuple[str | None, list[types.Content], str]:
    """Convert OpenAI-style chat messages to Gemini (system_instruction, contents, task_summary)."""
    system_parts: list[str] = []
    contents: list[types.Content] = []
    user_utterances: list[str] = []

    for msg in messages:
        role = msg.role.lower()
        text = _flatten_content(msg.content)

        if role in ("system", "developer"):
            if text.strip():
                system_parts.append(text.strip())
            continue

        if role == "user":
            if text.strip():
                user_utterances.append(text.strip())
            contents.append(types.Content(role="user", parts=[types.Part.from_text(text=text or " ")]))
            continue

        if role == "assistant":
            parts: list[types.Part] = []
            if text:
                parts.append(types.Part.from_text(text=text))
            if msg.tool_calls:
                for tc in msg.tool_calls:
                    fn = tc.get("function") or {}
                    fn_name = fn.get("name")
                    raw_args = fn.get("arguments", "{}")
                    if isinstance(raw_args, str):
                        try:
                            parsed_args = json.loads(raw_args) if raw_args.strip() else {}
                        except json.JSONDecodeError:
                            parsed_args = {"raw": raw_args}
                    elif isinstance(raw_args, dict):
                        parsed_args = raw_args
                    else:
                        parsed_args = {}
                    if fn_name:
                        parts.append(types.Part.from_function_call(name=fn_name, args=parsed_args))
            if parts:
                contents.append(types.Content(role="model", parts=parts))
            continue

        if role == "tool":
            tool_name = msg.name or msg.tool_call_id or "tool"
            try:
                parsed_resp = json.loads(text) if text.strip() else {}
                if not isinstance(parsed_resp, dict):
                    parsed_resp = {"result": parsed_resp}
            except json.JSONDecodeError:
                parsed_resp = {"result": text}
            contents.append(
                types.Content(
                    role="user",
                    parts=[types.Part.from_function_response(name=tool_name, response=parsed_resp)],
                )
            )
            continue

        # Fallback for any unrecognized role
        if text:
            contents.append(types.Content(role="user", parts=[types.Part.from_text(text=text)]))

    system_instruction = "\n\n".join(system_parts) if system_parts else None
    task_summary = user_utterances[-1] if user_utterances else (system_instruction or "Coding request")
    return system_instruction, contents, task_summary


def _convert_tools_to_gemini(tools: list[ToolDefinition] | None) -> list[types.Tool] | None:
    """Convert OpenAI function tool definitions to Gemini Tool declarations."""
    if not tools:
        return None
    declarations: list[types.FunctionDeclaration] = []
    for tool in tools:
        if tool.type != "function":
            continue
        fn = tool.function
        kwargs: dict[str, Any] = {"name": fn.name}
        if fn.description:
            kwargs["description"] = fn.description
        if fn.parameters:
            kwargs["parameters_json_schema"] = fn.parameters
        declarations.append(types.FunctionDeclaration(**kwargs))
    if not declarations:
        return None
    return [types.Tool(function_declarations=declarations)]


def _format_openai_tool_calls(tool_calls: list[GeminiToolCall]) -> list[dict[str, Any]]:
    return [
        {
            "id": tc.id,
            "type": "function",
            "function": {
                "name": tc.name,
                "arguments": json.dumps(tc.arguments),
            },
        }
        for tc in tool_calls
    ]


def _map_finish_reason(gemini_reason: str | None, has_tool_calls: bool) -> str:
    if has_tool_calls:
        return "tool_calls"
    if not gemini_reason:
        return "stop"
    upper = gemini_reason.upper()
    if "MAX_TOKENS" in upper or "LENGTH" in upper:
        return "length"
    if "SAFETY" in upper or "RECITATION" in upper or "BLOCK" in upper:
        return "content_filter"
    return "stop"


# ---------------------------------------------------------------------------
# OpenAI-Compatible Chat Completions Endpoint (Gemini-Only Inference)
# ---------------------------------------------------------------------------


@router.post("/v1/chat/completions")
async def chat_completions(
    request: ChatCompletionRequest,
    _auth_key: str = Depends(verify_modelpilot_api_key),
    provider: GeminiProvider = Depends(get_gemini_provider),
    compiler: TaskCompilerService = Depends(get_task_compiler),
    routing_engine: RoutingEngine = Depends(get_routing_engine),
    registry: ModelRegistry = Depends(get_model_registry),
    execution_service: ExecutionService = Depends(get_execution_service),
):
    """OpenAI-compatible /v1/chat/completions gateway powered exclusively by Google Gemini."""
    requested_model = request.model.strip()
    is_alias = requested_model in ALIAS_TO_STRATEGY
    direct_spec = registry.get_model(requested_model)

    if not is_alias and direct_spec is None:
        raise HTTPException(
            status_code=400,
            detail={
                "error": {
                    "message": (
                        f"Unsupported model '{requested_model}'. Use a ModelPilot alias "
                        f"({', '.join(ALIAS_TO_STRATEGY.keys())}) or a configured Gemini model ID."
                    ),
                    "type": "invalid_request_error",
                    "code": "model_not_found",
                }
            },
        )

    system_instruction, gemini_contents, task_summary = _convert_messages_to_gemini(request.messages)
    if not gemini_contents:
        raise HTTPException(
            status_code=400,
            detail={
                "error": {
                    "message": "At least one non-system message is required.",
                    "type": "invalid_request_error",
                    "code": "empty_messages",
                }
            },
        )

    gemini_tools = _convert_tools_to_gemini(request.tools)
    required_features: list[str] = []
    if gemini_tools:
        required_features.append("function_calling")
    if request.stream:
        required_features.append("streaming")

    task_plan: TaskExecutionPlan | None = None
    routing_decision: RoutingDecision | None = None
    candidate_models: list[str] = []

    if is_alias:
        strategy = ALIAS_TO_STRATEGY[requested_model]
        try:
            compiled = await compiler.analyze_task(task=task_summary)
            task_plan = compiled.task_plan
        except TaskCompilationError as exc:
            raise HTTPException(
                status_code=exc.status_code,
                detail={
                    "error": {
                        "message": exc.message,
                        "type": "task_compilation_error",
                        "code": "compilation_failed",
                    }
                },
            ) from exc

        try:
            routing_decision = routing_engine.route(
                task_plan=task_plan,
                budget_usd=request.budget_usd,
                strategy=strategy,
                required_features=required_features,
            )
        except NoEligibleModelError as exc:
            raise HTTPException(
                status_code=422,
                detail={
                    "error": {
                        "message": exc.message,
                        "type": "routing_error",
                        "code": "no_eligible_model",
                    }
                },
            ) from exc

        candidate_models = [routing_decision.selected_model, *routing_decision.fallback_models][:3]
    else:
        candidate_models = [requested_model]

    completion_id = f"chatcmpl-{uuid.uuid4().hex[:24]}"
    created_ts = int(time.time())

    # -----------------------------------------------------------------------
    # Streaming path (Server-Sent Events)
    # -----------------------------------------------------------------------
    if request.stream:
        selected_model = candidate_models[0]

        async def event_stream() -> AsyncIterator[str]:
            start = time.perf_counter()
            collected_text: list[str] = []
            collected_tool_calls: list[GeminiToolCall] = []
            final_usage = GeminiUsage()
            final_finish_reason: str | None = None

            try:
                async for chunk in provider.generate_stream(
                    model=selected_model,
                    contents=gemini_contents,
                    system_instruction=system_instruction,
                    temperature=request.temperature,
                    max_output_tokens=request.max_tokens,
                    tools=gemini_tools,
                ):
                    if chunk.usage is not None:
                        final_usage = chunk.usage
                    if chunk.finish_reason is not None:
                        final_finish_reason = chunk.finish_reason

                    delta: dict[str, Any] = {}
                    if chunk.delta_text:
                        collected_text.append(chunk.delta_text)
                        delta["content"] = chunk.delta_text
                    if chunk.tool_calls:
                        collected_tool_calls.extend(chunk.tool_calls)
                        delta["tool_calls"] = [
                            {
                                "index": idx,
                                **tc_dict,
                            }
                            for idx, tc_dict in enumerate(_format_openai_tool_calls(chunk.tool_calls))
                        ]

                    if delta:
                        payload = {
                            "id": completion_id,
                            "object": "chat.completion.chunk",
                            "created": created_ts,
                            "model": selected_model,
                            "choices": [
                                {
                                    "index": 0,
                                    "delta": delta,
                                    "finish_reason": None,
                                }
                            ],
                        }
                        yield f"data: {json.dumps(payload)}\n\n"

                mapped_reason = _map_finish_reason(final_finish_reason, bool(collected_tool_calls))
                done_payload: dict[str, Any] = {
                    "id": completion_id,
                    "object": "chat.completion.chunk",
                    "created": created_ts,
                    "model": selected_model,
                    "choices": [
                        {
                            "index": 0,
                            "delta": {},
                            "finish_reason": mapped_reason,
                        }
                    ],
                }
                if final_usage.total_tokens is not None:
                    done_payload["usage"] = {
                        "prompt_tokens": final_usage.input_tokens or 0,
                        "completion_tokens": final_usage.output_tokens or 0,
                        "total_tokens": final_usage.total_tokens or 0,
                    }
                yield f"data: {json.dumps(done_payload)}\n\n"
                yield "data: [DONE]\n\n"

                latency_ms = round((time.perf_counter() - start) * 1000.0, 2)
                spec = registry.get_model(selected_model)
                actual_cost, cost_note = calculate_actual_cost(spec, final_usage)
                await execution_service._persist(
                    ExecutionResult(
                        task_id=completion_id,
                        selected_model=selected_model,
                        execution_status="completed",
                        result="".join(collected_text),
                        usage=ExecutionUsage(
                            input_tokens=final_usage.input_tokens,
                            output_tokens=final_usage.output_tokens,
                            total_tokens=final_usage.total_tokens,
                            thoughts_tokens=final_usage.thoughts_tokens,
                        ),
                        estimated_cost=routing_decision.estimated_cost if routing_decision else None,
                        actual_cost=actual_cost,
                        actual_cost_note=cost_note,
                        latency_ms=latency_ms,
                        created_at=datetime.now(timezone.utc).isoformat(),
                        task_plan=task_plan,
                        routing_decision=routing_decision,
                        attempts=[
                            ExecutionAttempt(
                                model_id=selected_model,
                                status="completed",
                                latency_ms=latency_ms,
                            )
                        ],
                    )
                )
            except GeminiProviderError as exc:
                err_chunk = {
                    "error": {
                        "message": exc.message,
                        "type": "provider_error",
                        "code": exc.error_code,
                    }
                }
                yield f"data: {json.dumps(err_chunk)}\n\n"
                yield "data: [DONE]\n\n"
            except Exception:
                logger.exception("Unexpected error during streaming response.")
                err_chunk = {
                    "error": {
                        "message": "Stream interrupted due to an internal error.",
                        "type": "server_error",
                        "code": "stream_interrupted",
                    }
                }
                yield f"data: {json.dumps(err_chunk)}\n\n"
                yield "data: [DONE]\n\n"

        return StreamingResponse(
            event_stream(),
            media_type="text/event-stream",
            headers={
                "Cache-Control": "no-cache",
                "Connection": "keep-alive",
                "X-ModelPilot-Selected-Model": selected_model,
            },
        )

    # -----------------------------------------------------------------------
    # Non-streaming path with bounded fallback
    # -----------------------------------------------------------------------
    attempts: list[ExecutionAttempt] = []
    response = None
    executed_model: str | None = None
    last_error: GeminiProviderError | None = None

    for model_id in candidate_models:
        try:
            response = await provider.generate(
                model=model_id,
                contents=gemini_contents,
                system_instruction=system_instruction,
                temperature=request.temperature,
                max_output_tokens=request.max_tokens,
                tools=gemini_tools,
            )
            executed_model = model_id
            attempts.append(
                ExecutionAttempt(
                    model_id=model_id,
                    status="completed",
                    latency_ms=response.latency_ms,
                )
            )
            break
        except GeminiProviderError as exc:
            attempts.append(
                ExecutionAttempt(
                    model_id=model_id,
                    status="failed",
                    error_code=exc.error_code,
                    error_message=exc.message,
                )
            )
            last_error = exc
            if not exc.retryable and exc.status_code in (401, 403, 503):
                break
            continue

    if response is None or executed_model is None:
        raise HTTPException(
            status_code=last_error.status_code if last_error else 502,
            detail={
                "error": {
                    "message": last_error.message if last_error else "All eligible Gemini models failed.",
                    "type": "provider_error",
                    "code": last_error.error_code if last_error else "execution_failed",
                }
            },
        )

    spec = registry.get_model(executed_model)
    actual_cost, cost_note = calculate_actual_cost(spec, response.usage)
    await execution_service._persist(
        ExecutionResult(
            task_id=completion_id,
            selected_model=executed_model,
            execution_status="completed",
            result=response.text,
            usage=ExecutionUsage(
                input_tokens=response.usage.input_tokens,
                output_tokens=response.usage.output_tokens,
                total_tokens=response.usage.total_tokens,
                thoughts_tokens=response.usage.thoughts_tokens,
            ),
            estimated_cost=routing_decision.estimated_cost if routing_decision else None,
            actual_cost=actual_cost,
            actual_cost_note=cost_note,
            latency_ms=response.latency_ms,
            created_at=datetime.now(timezone.utc).isoformat(),
            task_plan=task_plan,
            routing_decision=routing_decision,
            attempts=attempts,
        )
    )

    message_obj: dict[str, Any] = {
        "role": "assistant",
        "content": response.text if response.text else None,
    }
    if response.tool_calls:
        message_obj["tool_calls"] = _format_openai_tool_calls(response.tool_calls)

    finish_reason = _map_finish_reason(response.finish_reason, bool(response.tool_calls))

    return {
        "id": completion_id,
        "object": "chat.completion",
        "created": created_ts,
        "model": executed_model,
        "choices": [
            {
                "index": 0,
                "message": message_obj,
                "finish_reason": finish_reason,
            }
        ],
        "usage": {
            "prompt_tokens": response.usage.input_tokens or 0,
            "completion_tokens": response.usage.output_tokens or 0,
            "total_tokens": response.usage.total_tokens or 0,
        },
        "modelpilot": {
            "requested_model": requested_model,
            "selected_model": executed_model,
            "complexity": task_plan.complexity_score if task_plan else None,
            "routing_reason": routing_decision.reason if routing_decision else "Direct Gemini model selected.",
            "estimated_cost": routing_decision.estimated_cost if routing_decision else None,
            "actual_cost": actual_cost,
            "latency_ms": response.latency_ms,
        },
    }
