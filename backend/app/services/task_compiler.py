from __future__ import annotations

import json
import re
from dataclasses import dataclass

from pydantic import ValidationError

from app.config import Settings, get_settings
from app.providers.gemini_provider import (
    GeminiProvider,
    GeminiProviderError,
    GeminiUsage,
    get_gemini_provider,
)
from app.schemas.task_plan import GeminiTaskPlanOutputSchema, TaskExecutionPlan

TASK_COMPILER_SYSTEM_PROMPT = """You are ModelPilot's Task Compiler.
Your sole responsibility is to analyze a software engineering or coding task and output a strictly valid JSON object representing a Task Execution Plan (TEP).

Rules:
1. Return ONLY a JSON object matching the required schema. Do not wrap in markdown fences or add commentary.
2. Score `complexity_score` objectively from 1 to 10:
   - 1-3: Simple explanation, one-liner, syntax question, small helper function, minor doc edit.
   - 4-6: Moderate component, CRUD endpoint, unit tests, standard UI form with validation, focused bug fix.
   - 7-8: Multi-file feature, authentication/RBAC system, database schema + API integration, complex debugging or refactoring.
   - 9-10: Distributed system architecture, security-critical cryptography/auth design, large-scale migration, deep performance optimization.
3. Choose `task_type` strictly from:
   code_explanation, code_generation, debugging, refactoring, testing,
   frontend_development, backend_development, fullstack_development,
   database_design, devops_infrastructure, architecture_design,
   security_review, documentation, data_engineering, general_coding.
4. Choose `reasoning_required`, `context_required`, and `risk_level` strictly from: low, medium, high.
5. Choose `required_capabilities` (at least 1) strictly from:
   code_explanation, code_generation, debugging, refactoring, testing,
   architecture, security_analysis, long_context, structured_reasoning,
   tool_use, documentation.
6. Estimate realistic `estimated_input_tokens` (minimum 50) and `estimated_output_tokens` (minimum 50) for executing the task.
7. Provide a concise, technical `explanation` justifying the complexity score, risk level, and required capabilities.
"""


class TaskCompilationError(Exception):
    """Raised when the Gemini Task Compiler fails to produce a valid TaskExecutionPlan."""

    def __init__(self, message: str, *, status_code: int = 502, details: str | None = None) -> None:
        super().__init__(message)
        self.message = message
        self.status_code = status_code
        self.details = details


@dataclass(frozen=True)
class CompilationResult:
    task_plan: TaskExecutionPlan
    compiler_model: str
    usage: GeminiUsage
    latency_ms: float


def _strip_json_fences(raw_text: str) -> str:
    text = raw_text.strip()
    fence_match = re.match(r"^```(?:json)?\s*(.*?)\s*```$", text, flags=re.DOTALL | re.IGNORECASE)
    if fence_match:
        return fence_match.group(1).strip()
    return text


class TaskCompilerService:
    """ROLE A: Uses Google Gemini to compile natural-language coding tasks into validated TEPs."""

    def __init__(
        self,
        provider: GeminiProvider | None = None,
        settings: Settings | None = None,
    ) -> None:
        self._settings = settings or get_settings()
        self._provider = provider or get_gemini_provider()

    @property
    def compiler_model(self) -> str:
        return self._settings.compiler_model

    async def analyze_task(self, task: str, context: str | None = None) -> CompilationResult:
        """Analyze a coding task via Gemini and validate the structured TaskExecutionPlan."""
        cleaned_task = task.strip()
        if len(cleaned_task) < 3:
            raise TaskCompilationError(
                "Task description must be at least 3 characters.",
                status_code=422,
            )

        user_prompt = f"Coding task:\n{cleaned_task}"
        if context and context.strip():
            user_prompt += f"\n\nAdditional context (character count={len(context.strip())}):\n{context.strip()[:4000]}"

        try:
            response = await self._provider.generate(
                model=self.compiler_model,
                contents=user_prompt,
                system_instruction=TASK_COMPILER_SYSTEM_PROMPT,
                temperature=0.1,
                response_mime_type="application/json",
                response_schema=GeminiTaskPlanOutputSchema,
            )
        except GeminiProviderError as exc:
            raise TaskCompilationError(
                f"Task compilation failed via Gemini: {exc.message}",
                status_code=exc.status_code,
                details=exc.error_code,
            ) from exc

        cleaned_json = _strip_json_fences(response.text)
        try:
            payload = json.loads(cleaned_json)
        except json.JSONDecodeError as exc:
            raise TaskCompilationError(
                "Gemini Task Compiler returned invalid JSON output.",
                status_code=502,
                details=str(exc),
            ) from exc

        if not isinstance(payload, dict):
            raise TaskCompilationError(
                "Gemini Task Compiler output must be a JSON object.",
                status_code=502,
            )

        try:
            task_plan = TaskExecutionPlan.model_validate(payload)
        except ValidationError as exc:
            raise TaskCompilationError(
                "Gemini Task Compiler output failed TaskExecutionPlan validation.",
                status_code=502,
                details=exc.json(),
            ) from exc

        return CompilationResult(
            task_plan=task_plan,
            compiler_model=self.compiler_model,
            usage=response.usage,
            latency_ms=response.latency_ms,
        )


_default_compiler: TaskCompilerService | None = None


def get_task_compiler() -> TaskCompilerService:
    global _default_compiler
    if _default_compiler is None:
        _default_compiler = TaskCompilerService()
    return _default_compiler
