from __future__ import annotations

from typing import Literal

from pydantic import BaseModel, Field

from app.routing.model_registry import GeminiModelSpec, ModelRegistry, get_model_registry
from app.schemas.task_plan import TaskExecutionPlan

RoutingStrategy = Literal["auto", "economy", "balanced", "reasoning"]

REASONING_RANK: dict[str, int] = {"low": 1, "medium": 2, "high": 3}


class NoEligibleModelError(Exception):
    """Raised when no configured Gemini model satisfies task requirements and constraints."""

    def __init__(self, message: str, *, rejections: list[ModelEvaluation]) -> None:
        super().__init__(message)
        self.message = message
        self.rejections = rejections


class ModelEvaluation(BaseModel):
    model_id: str
    display_name: str
    eligible: bool
    estimated_cost: float | None = None
    rejection_reasons: list[str] = Field(default_factory=list)


class RoutingDecision(BaseModel):
    selected_model: str
    display_name: str
    estimated_cost: float | None = None
    complexity: int
    strategy: RoutingStrategy = "auto"
    reason: str
    fallback_models: list[str] = Field(default_factory=list)
    candidates: list[ModelEvaluation] = Field(default_factory=list)


class RoutingEngine:
    """Intelligent, requirement-first, cost-optimizing Gemini model router."""

    def __init__(self, registry: ModelRegistry | None = None) -> None:
        self._registry = registry or get_model_registry()

    def _required_reasoning_rank(self, task_plan: TaskExecutionPlan, strategy: RoutingStrategy) -> int:
        base_rank = REASONING_RANK.get(task_plan.reasoning_required, 1)
        if strategy == "reasoning":
            return 3
        if strategy == "economy":
            # Never downgrade high-risk tasks below medium reasoning
            if task_plan.risk_level == "high":
                return max(2, base_rank)
            return min(base_rank, 2)
        if strategy == "balanced":
            return max(2, base_rank)

        # strategy == "auto": enforce high reasoning for high-complexity/high-risk tasks
        if task_plan.complexity_score >= 8 or (
            task_plan.reasoning_required == "high" and task_plan.risk_level == "high"
        ):
            return 3
        return base_rank

    def route(
        self,
        *,
        task_plan: TaskExecutionPlan,
        available_models: list[GeminiModelSpec] | None = None,
        budget_usd: float | None = None,
        strategy: RoutingStrategy = "auto",
        excluded_models: set[str] | None = None,
        required_features: list[str] | None = None,
    ) -> RoutingDecision:
        """Select the lowest-cost eligible Gemini model that satisfies all task requirements."""
        models = available_models if available_models is not None else self._registry.list_models()
        excluded = excluded_models or set()
        req_features = set(required_features or [])
        req_capabilities = set(task_plan.required_capabilities)
        req_reasoning_rank = self._required_reasoning_rank(task_plan, strategy)

        evaluations: list[ModelEvaluation] = []
        eligible_pairs: list[tuple[GeminiModelSpec, float | None]] = []

        for model in models:
            reasons: list[str] = []

            # Step 3a: Availability & fallback exclusion
            if model.model_id in excluded:
                reasons.append("Excluded from this attempt (previously failed or bypassed).")
            if model.availability == "unavailable":
                reasons.append("Model is marked unavailable for the configured API key.")

            # Step 3b: Required capabilities (never pick a model just because it is cheap)
            model_caps = set(model.capabilities)
            missing_caps = sorted(req_capabilities - model_caps)
            if missing_caps:
                reasons.append(f"Missing required capabilities: {', '.join(missing_caps)}.")

            # Step 3c: Required features (e.g. function_calling, streaming)
            model_features = set(model.supported_features)
            missing_features = sorted(req_features - model_features)
            if missing_features:
                reasons.append(f"Missing required features: {', '.join(missing_features)}.")

            # Step 1 & 3d: Complexity & reasoning tier check
            if task_plan.complexity_score > model.max_recommended_complexity:
                reasons.append(
                    f"Task complexity ({task_plan.complexity_score}/10) exceeds model limit ({model.max_recommended_complexity}/10)."
                )
            model_reasoning_rank = REASONING_RANK.get(model.reasoning_tier, 1)
            if model_reasoning_rank < req_reasoning_rank:
                reasons.append(
                    f"Model reasoning tier '{model.reasoning_tier}' is below required level for this task."
                )

            # Step 4: Context window and output token limits
            if (
                model.context_window is not None
                and task_plan.estimated_input_tokens > model.context_window
            ):
                reasons.append(
                    f"Estimated input tokens ({task_plan.estimated_input_tokens}) exceed context window ({model.context_window})."
                )
            if (
                model.max_output_tokens is not None
                and task_plan.estimated_output_tokens > model.max_output_tokens
            ):
                reasons.append(
                    f"Estimated output tokens ({task_plan.estimated_output_tokens}) exceed max output tokens ({model.max_output_tokens})."
                )

            # Step 5: Estimate execution cost
            est_cost = model.estimate_cost(
                task_plan.estimated_input_tokens,
                task_plan.estimated_output_tokens,
            )

            # Step 6: User budget check
            if budget_usd is not None:
                if est_cost is None:
                    reasons.append("Cannot verify budget compliance because model pricing is unknown.")
                elif est_cost > budget_usd:
                    reasons.append(
                        f"Estimated cost (${est_cost:.6f}) exceeds budget (${budget_usd:.6f})."
                    )

            is_eligible = len(reasons) == 0
            evaluations.append(
                ModelEvaluation(
                    model_id=model.model_id,
                    display_name=model.display_name,
                    eligible=is_eligible,
                    estimated_cost=est_cost,
                    rejection_reasons=reasons,
                )
            )
            if is_eligible:
                eligible_pairs.append((model, est_cost))

        if not eligible_pairs:
            summary = "; ".join(
                f"{ev.model_id}: {' '.join(ev.rejection_reasons)}" for ev in evaluations
            )
            raise NoEligibleModelError(
                f"No eligible Gemini model satisfies the task requirements ({summary or 'no models configured'}).",
                rejections=evaluations,
            )

        # Step 7: Select lowest-cost eligible model (prefer verified pricing over unknown)
        eligible_pairs.sort(
            key=lambda pair: (
                pair[1] is None,
                pair[1] if pair[1] is not None else float("inf"),
                pair[0].max_recommended_complexity,
                pair[0].model_id,
            )
        )

        chosen_model, chosen_cost = eligible_pairs[0]
        fallback_ids = [m.model_id for m, _ in eligible_pairs[1:]]

        # Step 8: Human-readable explanation
        cost_phrase = (
            f"estimated cost ${chosen_cost:.6f}"
            if chosen_cost is not None
            else "unverified pricing (unknown cost)"
        )
        budget_phrase = f" within budget ${budget_usd:.6f}" if budget_usd is not None else ""
        caps_phrase = ", ".join(task_plan.required_capabilities)
        reason = (
            f"Selected {chosen_model.display_name} ({chosen_model.model_id}) via '{strategy}' strategy: "
            f"satisfies complexity {task_plan.complexity_score}/10, '{task_plan.reasoning_required}' reasoning, "
            f"and capabilities [{caps_phrase}] at the lowest {cost_phrase}{budget_phrase}."
        )

        return RoutingDecision(
            selected_model=chosen_model.model_id,
            display_name=chosen_model.display_name,
            estimated_cost=chosen_cost,
            complexity=task_plan.complexity_score,
            strategy=strategy,
            reason=reason,
            fallback_models=fallback_ids,
            candidates=evaluations,
        )


_default_router: RoutingEngine | None = None


def get_routing_engine() -> RoutingEngine:
    global _default_router
    if _default_router is None:
        _default_router = RoutingEngine()
    return _default_router
