from __future__ import annotations

from typing import Literal

from pydantic import BaseModel, Field

from app.config import Settings, get_settings
from app.providers.gemini_provider import GeminiProvider, ProviderStatusResponse

AvailabilityStatus = Literal["available", "unavailable", "unknown"]
PricingStatus = Literal["verified_standard_tier", "unknown"]


class GeminiModelSpec(BaseModel):
    """Metadata record for a configured Google Gemini model."""

    model_id: str
    display_name: str
    provider: str = "google-gemini"
    capabilities: list[str] = Field(default_factory=list)
    context_window: int | None = None
    max_output_tokens: int | None = None
    input_price_per_million: float | None = None
    output_price_per_million: float | None = None
    pricing_status: PricingStatus = "unknown"
    pricing_note: str | None = None
    max_recommended_complexity: int = Field(default=10, ge=1, le=10)
    reasoning_tier: Literal["low", "medium", "high"] = "medium"
    availability: AvailabilityStatus = "unknown"
    verified_via_api: bool = False
    supported_features: list[str] = Field(default_factory=list)
    limitations: list[str] = Field(default_factory=list)

    def estimate_cost(self, input_tokens: int | None, output_tokens: int | None) -> float | None:
        """Calculate USD cost when both token counts and verified pricing are available."""
        if (
            self.input_price_per_million is None
            or self.output_price_per_million is None
            or input_tokens is None
            or output_tokens is None
        ):
            return None
        input_cost = (input_tokens / 1_000_000.0) * self.input_price_per_million
        output_cost = (output_tokens / 1_000_000.0) * self.output_price_per_million
        return round(input_cost + output_cost, 8)


class RoutingAliasSpec(BaseModel):
    """ModelPilot virtual routing alias exposed via /v1/models."""

    id: str
    description: str
    strategy: str


# Verified Google Gemini API model catalog (ai.google.dev standard paid tier)
# Pricing and limits are configurable and never fabricated for unrecognized models.
VERIFIED_GEMINI_CATALOG: dict[str, dict] = {
    "gemini-3.5-flash-lite": {
        "display_name": "Gemini 3.5 Flash-Lite",
        "capabilities": [
            "code_explanation",
            "code_generation",
            "documentation",
            "testing",
            "tool_use",
            "long_context",
        ],
        "context_window": 1_048_576,
        "max_output_tokens": 65_536,
        "input_price_per_million": 0.30,
        "output_price_per_million": 2.50,
        "pricing_status": "verified_standard_tier",
        "pricing_note": "Standard Gemini Developer API paid tier ($0.30 / 1M input, $2.50 / 1M output incl. thinking tokens).",
        "max_recommended_complexity": 4,
        "reasoning_tier": "low",
        "supported_features": [
            "generateContent",
            "streaming",
            "structured_output",
            "function_calling",
            "context_caching",
        ],
        "limitations": [
            "Optimized for fast, low-complexity tasks; not intended for deep architectural or security reasoning.",
            "API availability and rate limits depend on the configured GEMINI_API_KEY tier.",
        ],
    },
    "gemini-3.5-flash": {
        "display_name": "Gemini 3.5 Flash",
        "capabilities": [
            "code_explanation",
            "code_generation",
            "debugging",
            "refactoring",
            "testing",
            "documentation",
            "structured_reasoning",
            "tool_use",
            "long_context",
        ],
        "context_window": 1_048_576,
        "max_output_tokens": 65_536,
        "input_price_per_million": 1.50,
        "output_price_per_million": 9.00,
        "pricing_status": "verified_standard_tier",
        "pricing_note": "Standard Gemini Developer API paid tier ($1.50 / 1M input, $9.00 / 1M output).",
        "max_recommended_complexity": 7,
        "reasoning_tier": "medium",
        "supported_features": [
            "generateContent",
            "streaming",
            "structured_output",
            "function_calling",
            "thinking",
            "context_caching",
        ],
        "limitations": [
            "Thinking tokens count toward output token budgets.",
            "For highest-complexity architecture or security tasks (complexity >= 8), Gemini 3.1 Pro Preview is preferred.",
        ],
    },
    "gemini-3.1-pro-preview": {
        "display_name": "Gemini 3.1 Pro Preview",
        "capabilities": [
            "code_explanation",
            "code_generation",
            "debugging",
            "refactoring",
            "testing",
            "architecture",
            "security_analysis",
            "documentation",
            "structured_reasoning",
            "tool_use",
            "long_context",
        ],
        "context_window": 1_048_576,
        "max_output_tokens": 65_536,
        "input_price_per_million": 2.00,
        "output_price_per_million": 12.00,
        "pricing_status": "verified_standard_tier",
        "pricing_note": "Standard Gemini Developer API paid tier for prompts <= 200k tokens ($2.00 / 1M input, $12.00 / 1M output incl. thinking).",
        "max_recommended_complexity": 10,
        "reasoning_tier": "high",
        "supported_features": [
            "generateContent",
            "streaming",
            "structured_output",
            "function_calling",
            "thinking",
            "context_caching",
        ],
        "limitations": [
            "Higher latency, cost, and stricter rate limits on free/lower tiers.",
            "Prompts exceeding 200k tokens incur higher tiered pricing ($4.00 / 1M input, $18.00 / 1M output).",
        ],
    },
    "gemini-2.5-flash-lite": {
        "display_name": "Gemini 2.5 Flash-Lite",
        "capabilities": [
            "code_explanation",
            "code_generation",
            "documentation",
            "testing",
            "tool_use",
            "long_context",
        ],
        "context_window": 1_048_576,
        "max_output_tokens": 65_536,
        "input_price_per_million": 0.10,
        "output_price_per_million": 0.40,
        "pricing_status": "verified_standard_tier",
        "pricing_note": "Standard Gemini Developer API paid tier ($0.10 / 1M input, $0.40 / 1M output).",
        "max_recommended_complexity": 4,
        "reasoning_tier": "low",
        "supported_features": [
            "generateContent",
            "streaming",
            "structured_output",
            "function_calling",
            "context_caching",
        ],
        "limitations": [
            "Optimized for lightweight, low-complexity tasks; not intended for deep architectural reasoning.",
            "API availability and rate limits depend on the configured GEMINI_API_KEY tier.",
        ],
    },
    "gemini-2.5-flash": {
        "display_name": "Gemini 2.5 Flash",
        "capabilities": [
            "code_explanation",
            "code_generation",
            "debugging",
            "refactoring",
            "testing",
            "documentation",
            "structured_reasoning",
            "tool_use",
            "long_context",
        ],
        "context_window": 1_048_576,
        "max_output_tokens": 65_536,
        "input_price_per_million": 0.30,
        "output_price_per_million": 2.50,
        "pricing_status": "verified_standard_tier",
        "pricing_note": "Standard Gemini Developer API paid tier ($0.30 / 1M text input, $2.50 / 1M output incl. thinking tokens).",
        "max_recommended_complexity": 7,
        "reasoning_tier": "medium",
        "supported_features": [
            "generateContent",
            "streaming",
            "structured_output",
            "function_calling",
            "thinking",
            "context_caching",
        ],
        "limitations": [
            "Output pricing includes thinking tokens.",
            "For highest-complexity architecture or security tasks (complexity >= 8), Gemini 2.5 Pro is preferred.",
        ],
    },
    "gemini-2.5-pro": {
        "display_name": "Gemini 2.5 Pro",
        "capabilities": [
            "code_explanation",
            "code_generation",
            "debugging",
            "refactoring",
            "testing",
            "architecture",
            "security_analysis",
            "documentation",
            "structured_reasoning",
            "tool_use",
            "long_context",
        ],
        "context_window": 1_048_576,
        "max_output_tokens": 65_536,
        "input_price_per_million": 1.25,
        "output_price_per_million": 10.00,
        "pricing_status": "verified_standard_tier",
        "pricing_note": "Standard Gemini Developer API paid tier for prompts <= 200k tokens ($1.25 / 1M input, $10.00 / 1M output).",
        "max_recommended_complexity": 10,
        "reasoning_tier": "high",
        "supported_features": [
            "generateContent",
            "streaming",
            "structured_output",
            "function_calling",
            "thinking",
            "context_caching",
        ],
        "limitations": [
            "Higher latency and cost per token than Flash models.",
            "Prompts exceeding 200k tokens incur higher tiered pricing on Google's paid tier.",
        ],
    },
}

ROUTING_ALIASES: list[RoutingAliasSpec] = [
    RoutingAliasSpec(
        id="modelpilot/auto",
        description="Automatic Task Compiler + lowest-cost eligible Gemini model routing.",
        strategy="auto",
    ),
    RoutingAliasSpec(
        id="modelpilot/economy",
        description="Cost-prioritized Gemini routing for low-to-medium complexity tasks.",
        strategy="economy",
    ),
    RoutingAliasSpec(
        id="modelpilot/balanced",
        description="Balanced Gemini routing prioritizing Gemini 2.5 Flash class models.",
        strategy="balanced",
    ),
    RoutingAliasSpec(
        id="modelpilot/reasoning",
        description="High-capability Gemini routing for complex architecture, security, and debugging.",
        strategy="reasoning",
    ),
]


class ModelRegistry:
    """Configurable registry of Google Gemini models and ModelPilot routing aliases."""

    def __init__(
        self,
        settings: Settings | None = None,
        custom_catalog: dict[str, dict] | None = None,
    ) -> None:
        self._settings = settings or get_settings()
        self._catalog = dict(VERIFIED_GEMINI_CATALOG)
        if custom_catalog:
            self._catalog.update(custom_catalog)
        self._models: dict[str, GeminiModelSpec] = {}
        self._load_configured_models()

    def _load_configured_models(self) -> None:
        self._models.clear()
        for model_id in self._settings.configured_model_list:
            meta = self._catalog.get(model_id)
            if meta is not None:
                self._models[model_id] = GeminiModelSpec(
                    model_id=model_id,
                    **meta,
                )
            else:
                # Never fabricate capabilities or prices for unverified models
                self._models[model_id] = GeminiModelSpec(
                    model_id=model_id,
                    display_name=model_id,
                    capabilities=[],
                    context_window=None,
                    max_output_tokens=None,
                    input_price_per_million=None,
                    output_price_per_million=None,
                    pricing_status="unknown",
                    pricing_note="Pricing and capabilities are unverified for this configured model ID.",
                    availability="unknown",
                    verified_via_api=False,
                    supported_features=[],
                    limitations=["Metadata not verified in local catalog; verify via /api/providers."],
                )

    def list_models(self) -> list[GeminiModelSpec]:
        return list(self._models.values())

    def get_model(self, model_id: str) -> GeminiModelSpec | None:
        return self._models.get(model_id)

    def list_aliases(self) -> list[RoutingAliasSpec]:
        return list(ROUTING_ALIASES)

    def is_valid_alias(self, alias: str) -> bool:
        return any(a.id == alias for a in ROUTING_ALIASES)

    def apply_provider_status(self, status: ProviderStatusResponse) -> None:
        """Update model availability and token limits from live GeminiProvider connectivity results."""
        for item in status.models:
            spec = self._models.get(item.model_id)
            if spec is None:
                continue
            if item.available is True:
                spec.availability = "available"
            elif item.available is False:
                spec.availability = "unavailable"
            else:
                spec.availability = "unknown"

            spec.verified_via_api = item.verified_via_api
            if item.input_token_limit is not None:
                spec.context_window = item.input_token_limit
            if item.output_token_limit is not None:
                spec.max_output_tokens = item.output_token_limit

    async def sync_with_provider(self, provider: GeminiProvider) -> ProviderStatusResponse:
        """Query GeminiProvider connectivity and update registry availability in-place."""
        status = await provider.check_connectivity()
        self.apply_provider_status(status)
        return status


_default_registry: ModelRegistry | None = None


def get_model_registry() -> ModelRegistry:
    global _default_registry
    if _default_registry is None:
        _default_registry = ModelRegistry()
    return _default_registry
