import time

from fastapi import APIRouter, Depends, Query

from app.providers.gemini_provider import GeminiProvider, get_gemini_provider
from app.routing.model_registry import (
    GeminiModelSpec,
    ModelRegistry,
    RoutingAliasSpec,
    get_model_registry,
)

router = APIRouter(tags=["models"])


@router.get("/v1/models")
async def list_v1_models(
    refresh: bool = Query(default=False, description="Sync live availability with Gemini API"),
    registry: ModelRegistry = Depends(get_model_registry),
    provider: GeminiProvider = Depends(get_gemini_provider),
) -> dict:
    """OpenAI-compatible model listing returning ModelPilot routing aliases and configured Gemini models."""
    if refresh:
        await registry.sync_with_provider(provider)

    created_ts = int(time.time())
    data: list[dict] = []

    for alias in registry.list_aliases():
        data.append(
            {
                "id": alias.id,
                "object": "model",
                "created": created_ts,
                "owned_by": "modelpilot",
                "type": "routing_alias",
                "description": alias.description,
                "strategy": alias.strategy,
            }
        )

    for model in registry.list_models():
        data.append(
            {
                "id": model.model_id,
                "object": "model",
                "created": created_ts,
                "owned_by": "google-gemini",
                "type": "gemini_model",
                "display_name": model.display_name,
                "availability": model.availability,
                "verified_via_api": model.verified_via_api,
                "context_window": model.context_window,
                "max_output_tokens": model.max_output_tokens,
                "pricing_status": model.pricing_status,
                "input_price_per_million": model.input_price_per_million,
                "output_price_per_million": model.output_price_per_million,
                "capabilities": model.capabilities,
            }
        )

    return {"object": "list", "data": data}


@router.get("/api/models")
async def list_registry_models(
    refresh: bool = Query(default=False, description="Sync live availability with Gemini API"),
    registry: ModelRegistry = Depends(get_model_registry),
    provider: GeminiProvider = Depends(get_gemini_provider),
) -> dict:
    """Detailed ModelPilot registry endpoint for the dashboard."""
    if refresh:
        await registry.sync_with_provider(provider)

    models: list[GeminiModelSpec] = registry.list_models()
    aliases: list[RoutingAliasSpec] = registry.list_aliases()
    return {
        "provider": "google-gemini",
        "aliases": [a.model_dump() for a in aliases],
        "models": [m.model_dump() for m in models],
    }
