from __future__ import annotations

from typing import Literal

from pydantic import BaseModel, ConfigDict, Field, field_validator

TaskCategory = Literal[
    "code_explanation",
    "code_generation",
    "debugging",
    "refactoring",
    "testing",
    "frontend_development",
    "backend_development",
    "fullstack_development",
    "database_design",
    "devops_infrastructure",
    "architecture_design",
    "security_review",
    "documentation",
    "data_engineering",
    "general_coding",
]

RequirementLevel = Literal["low", "medium", "high"]

ModelCapability = Literal[
    "code_explanation",
    "code_generation",
    "debugging",
    "refactoring",
    "testing",
    "architecture",
    "security_analysis",
    "long_context",
    "structured_reasoning",
    "tool_use",
    "documentation",
]


class GeminiTaskPlanOutputSchema(BaseModel):
    """Gemini-compatible response_schema (omits additionalProperties for Gemini API compatibility)."""

    task_type: TaskCategory
    programming_language: str
    framework: str | None = None
    complexity_score: int
    reasoning_required: RequirementLevel
    context_required: RequirementLevel
    risk_level: RequirementLevel
    required_capabilities: list[ModelCapability]
    estimated_input_tokens: int
    estimated_output_tokens: int
    explanation: str


class TaskExecutionPlan(BaseModel):
    """Structured Task Execution Plan (TEP) produced by the Gemini Task Compiler."""

    model_config = ConfigDict(extra="forbid")

    task_type: TaskCategory
    programming_language: str = Field(..., min_length=1, max_length=64)
    framework: str | None = Field(default=None, max_length=64)
    complexity_score: int = Field(..., ge=1, le=10)
    reasoning_required: RequirementLevel
    context_required: RequirementLevel
    risk_level: RequirementLevel
    required_capabilities: list[ModelCapability] = Field(..., min_length=1, max_length=11)
    estimated_input_tokens: int = Field(..., ge=1, le=1_048_576)
    estimated_output_tokens: int = Field(..., ge=1, le=65_536)
    explanation: str = Field(..., min_length=5, max_length=2000)

    @field_validator("programming_language", "explanation")
    @classmethod
    def _strip_non_empty(cls, value: str) -> str:
        cleaned = value.strip()
        if not cleaned:
            raise ValueError("Field must not be empty or whitespace.")
        return cleaned

    @field_validator("framework")
    @classmethod
    def _normalize_framework(cls, value: str | None) -> str | None:
        if value is None:
            return None
        cleaned = value.strip()
        if not cleaned or cleaned.lower() in {"none", "null", "n/a"}:
            return None
        return cleaned

    @field_validator("required_capabilities")
    @classmethod
    def _deduplicate_capabilities(cls, value: list[ModelCapability]) -> list[ModelCapability]:
        seen: set[str] = set()
        deduped: list[ModelCapability] = []
        for cap in value:
            if cap not in seen:
                seen.add(cap)
                deduped.append(cap)
        return deduped


class AnalyzeTaskRequest(BaseModel):
    task: str = Field(..., min_length=3, max_length=50_000)
    context: str | None = Field(default=None, max_length=100_000)

    @field_validator("task")
    @classmethod
    def _strip_task(cls, value: str) -> str:
        cleaned = value.strip()
        if len(cleaned) < 3:
            raise ValueError("Task description must be at least 3 characters.")
        return cleaned


class CompilerUsageSummary(BaseModel):
    input_tokens: int | None = None
    output_tokens: int | None = None
    total_tokens: int | None = None


class AnalyzeTaskResponse(BaseModel):
    success: bool = True
    task_plan: TaskExecutionPlan
    compiler_model: str
    compiler_usage: CompilerUsageSummary
    latency_ms: float
