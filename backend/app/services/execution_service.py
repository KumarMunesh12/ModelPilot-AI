from __future__ import annotations

import logging
import uuid
from datetime import datetime, timezone
from typing import Any, Awaitable, Callable, Literal

from pydantic import BaseModel, Field

from app.providers.gemini_provider import (
    GeminiAuthenticationError,
    GeminiConfigError,
    GeminiProvider,
    GeminiProviderError,
    GeminiResponse,
    GeminiUsage,
    get_gemini_provider,
)
from app.routing.model_registry import GeminiModelSpec, ModelRegistry, get_model_registry
from app.routing.router import (
    NoEligibleModelError,
    RoutingDecision,
    RoutingEngine,
    RoutingStrategy,
    get_routing_engine,
)
from app.schemas.task_plan import TaskExecutionPlan
from app.services.task_compiler import (
    TaskCompilationError,
    TaskCompilerService,
    get_task_compiler,
)

logger = logging.getLogger(__name__)

MAX_FALLBACK_ATTEMPTS = 3

CODING_EXECUTION_SYSTEM_PROMPT = """You are a senior software engineer executing a coding task routed through ModelPilot AI.
Provide clear, accurate, production-ready technical answers and code.
Do not fabricate tool outputs or claim to have edited local files directly; provide clean code and instructions for the connected coding agent or user."""


class ExecutionAttempt(BaseModel):
    model_id: str
    status: Literal["completed", "failed"]
    latency_ms: float | None = None
    error_code: str | None = None
    error_message: str | None = None


class ExecutionUsage(BaseModel):
    input_tokens: int | None = None
    output_tokens: int | None = None
    total_tokens: int | None = None
    thoughts_tokens: int | None = None


class ExecutionResult(BaseModel):
    task_id: str
    selected_model: str
    execution_status: Literal["completed", "failed"]
    result: str
    usage: ExecutionUsage
    estimated_cost: float | None = None
    actual_cost: float | None = None
    actual_cost_note: str | None = None
    latency_ms: float
    created_at: str
    task_plan: TaskExecutionPlan | None = None
    routing_decision: RoutingDecision | None = None
    attempts: list[ExecutionAttempt] = Field(default_factory=list)


class ExecutionError(Exception):
    """Raised when coding task execution cannot complete on any eligible model."""

    def __init__(
        self,
        message: str,
        *,
        status_code: int = 502,
        attempts: list[ExecutionAttempt] | None = None,
    ) -> None:
        super().__init__(message)
        self.message = message
        self.status_code = status_code
        self.attempts = attempts or []


PersistenceHook = Callable[[ExecutionResult], Awaitable[None]]


def calculate_actual_cost(
    model_spec: GeminiModelSpec | None,
    usage: GeminiUsage,
) -> tuple[float | None, str]:
    """Compute actual USD cost strictly from real usage metadata and verified pricing."""
    if model_spec is None or model_spec.pricing_status != "verified_standard_tier":
        return None, "Actual cost unavailable: model pricing is unverified."

    if usage.input_tokens is None or usage.output_tokens is None:
        return None, "Actual cost unavailable: provider response did not include token usage metadata."

    billable_output = usage.output_tokens + (usage.thoughts_tokens or 0)
    cost = model_spec.estimate_cost(usage.input_tokens, billable_output)
    if cost is None:
        return None, "Actual cost unavailable: pricing metadata incomplete."

    return cost, f"Calculated from actual Gemini token usage using {model_spec.pricing_status} pricing."


class ExecutionService:
    """ROLE B: Orchestrates task compilation, model routing, Gemini execution, fallback, and metrics."""

    def __init__(
        self,
        provider: GeminiProvider | None = None,
        compiler: TaskCompilerService | None = None,
        routing_engine: RoutingEngine | None = None,
        registry: ModelRegistry | None = None,
        persistence_hook: PersistenceHook | None = None,
    ) -> None:
        self._provider = provider or get_gemini_provider()
        self._compiler = compiler or get_task_compiler()
        self._router = routing_engine or get_routing_engine()
        self._registry = registry or get_model_registry()
        self._persistence_hook = persistence_hook
        self._history: list[ExecutionResult] = []

    def set_persistence_hook(self, hook: PersistenceHook | None) -> None:
        self._persistence_hook = hook

    def list_recent_executions(self, limit: int = 50) -> list[ExecutionResult]:
        return list(reversed(self._history[-limit:]))

    async def _persist(self, record: ExecutionResult) -> None:
        self._history.append(record)
        if len(self._history) > 200:
            self._history = self._history[-200:]
        if self._persistence_hook is not None:
            try:
                await self._persistence_hook(record)
            except Exception as exc:
                logger.warning("Execution persistence hook failed: %s", exc)

    async def execute_task(
        self,
        *,
        task: str,
        context: str | None = None,
        budget_usd: float | None = None,
        strategy: RoutingStrategy = "auto",
        task_plan: TaskExecutionPlan | None = None,
        model_override: str | None = None,
        system_instruction: str | None = None,
        temperature: float | None = None,
        max_output_tokens: int | None = None,
    ) -> ExecutionResult:
        """Analyze, route, and execute a coding task via Google Gemini with bounded fallback."""
        task_id = f"task_{uuid.uuid4().hex[:12]}"
        created_at = datetime.now(timezone.utc).isoformat()
        routing_decision: RoutingDecision | None = None
        candidate_models: list[str] = []
        estimated_cost: float | None = None

        if model_override is not None:
            spec = self._registry.get_model(model_override)
            if spec is None:
                raise ExecutionError(
                    f"Model '{model_override}' is not in the configured Gemini model registry.",
                    status_code=400,
                )
            candidate_models = [model_override]
            if task_plan is not None:
                estimated_cost = spec.estimate_cost(
                    task_plan.estimated_input_tokens,
                    task_plan.estimated_output_tokens,
                )
        else:
            if task_plan is None:
                try:
                    compiled = await self._compiler.analyze_task(task=task, context=context)
                    task_plan = compiled.task_plan
                except TaskCompilationError as exc:
                    raise ExecutionError(
                        exc.message,
                        status_code=exc.status_code,
                    ) from exc

            try:
                routing_decision = self._router.route(
                    task_plan=task_plan,
                    budget_usd=budget_usd,
                    strategy=strategy,
                )
            except NoEligibleModelError as exc:
                raise ExecutionError(exc.message, status_code=422) from exc

            candidate_models = [
                routing_decision.selected_model,
                *routing_decision.fallback_models,
            ][:MAX_FALLBACK_ATTEMPTS]
            estimated_cost = routing_decision.estimated_cost

        prompt = task.strip()
        if context and context.strip():
            prompt = f"{prompt}\n\nContext:\n{context.strip()}"

        effective_system = system_instruction or CODING_EXECUTION_SYSTEM_PROMPT
        attempts: list[ExecutionAttempt] = []
        response: GeminiResponse | None = None
        executed_model: str | None = None
        last_error: GeminiProviderError | None = None

        for model_id in candidate_models:
            try:
                response = await self._provider.generate(
                    model=model_id,
                    contents=prompt,
                    system_instruction=effective_system,
                    temperature=temperature,
                    max_output_tokens=max_output_tokens,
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
            except (GeminiAuthenticationError, GeminiConfigError) as exc:
                # Never retry auth/config failures across models
                attempts.append(
                    ExecutionAttempt(
                        model_id=model_id,
                        status="failed",
                        error_code=exc.error_code,
                        error_message=exc.message,
                    )
                )
                last_error = exc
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
                logger.warning(
                    "Model %s failed (%s); checking eligible fallback models.",
                    model_id,
                    exc.error_code,
                )
                continue

        # Bounded degraded fallback: if strict candidates failed due to quota/availability (429/503/404),
        # try the highest-capability remaining model that still respects budget and context limits.
        if (
            response is None
            and model_override is None
            and last_error is not None
            and (last_error.retryable or last_error.status_code == 404)
            and len(attempts) < MAX_FALLBACK_ATTEMPTS
        ):
            tried_ids = {a.model_id for a in attempts}
            degraded_candidates = [
                m
                for m in self._registry.list_models()
                if m.model_id not in tried_ids
                and m.availability != "unavailable"
                and (
                    task_plan is None
                    or m.context_window is None
                    or task_plan.estimated_input_tokens <= m.context_window
                )
                and (
                    budget_usd is None
                    or (
                        task_plan is not None
                        and (c := m.estimate_cost(task_plan.estimated_input_tokens, task_plan.estimated_output_tokens))
                        is not None
                        and c <= budget_usd
                    )
                )
            ]
            degraded_candidates.sort(key=lambda m: (-m.max_recommended_complexity, m.model_id))
            for fallback_spec in degraded_candidates[: MAX_FALLBACK_ATTEMPTS - len(attempts)]:
                try:
                    response = await self._provider.generate(
                        model=fallback_spec.model_id,
                        contents=prompt,
                        system_instruction=effective_system,
                        temperature=temperature,
                        max_output_tokens=max_output_tokens,
                    )
                    executed_model = fallback_spec.model_id
                    attempts.append(
                        ExecutionAttempt(
                            model_id=fallback_spec.model_id,
                            status="completed",
                            latency_ms=response.latency_ms,
                        )
                    )
                    break
                except GeminiProviderError as exc:
                    attempts.append(
                        ExecutionAttempt(
                            model_id=fallback_spec.model_id,
                            status="failed",
                            error_code=exc.error_code,
                            error_message=exc.message,
                        )
                    )
                    last_error = exc
                    continue

        if response is None or executed_model is None:
            failed_record = ExecutionResult(
                task_id=task_id,
                selected_model=candidate_models[0],
                execution_status="failed",
                result="",
                usage=ExecutionUsage(),
                estimated_cost=estimated_cost,
                actual_cost=None,
                actual_cost_note="Execution failed before receiving a model response.",
                latency_ms=0.0,
                created_at=created_at,
                task_plan=task_plan,
                routing_decision=routing_decision,
                attempts=attempts,
            )
            await self._persist(failed_record)
            err_msg = last_error.message if last_error else "All eligible Gemini models failed."
            err_status = last_error.status_code if last_error else 502
            raise ExecutionError(err_msg, status_code=err_status, attempts=attempts)

        executed_spec = self._registry.get_model(executed_model)
        if task_plan is not None and executed_spec is not None:
            estimated_cost = executed_spec.estimate_cost(
                task_plan.estimated_input_tokens,
                task_plan.estimated_output_tokens,
            )

        actual_cost, cost_note = calculate_actual_cost(executed_spec, response.usage)

        result = ExecutionResult(
            task_id=task_id,
            selected_model=executed_model,
            execution_status="completed",
            result=response.text,
            usage=ExecutionUsage(
                input_tokens=response.usage.input_tokens,
                output_tokens=response.usage.output_tokens,
                total_tokens=response.usage.total_tokens,
                thoughts_tokens=response.usage.thoughts_tokens,
            ),
            estimated_cost=estimated_cost,
            actual_cost=actual_cost,
            actual_cost_note=cost_note,
            latency_ms=response.latency_ms,
            created_at=created_at,
            task_plan=task_plan,
            routing_decision=routing_decision,
            attempts=attempts,
        )
        await self._persist(result)
        return result


_default_execution_service: ExecutionService | None = None


def get_execution_service() -> ExecutionService:
    global _default_execution_service
    if _default_execution_service is None:
        _default_execution_service = ExecutionService()
    return _default_execution_service
