from fastapi.testclient import TestClient

from app.config import Settings
from app.main import app
from app.providers.gemini_provider import ProviderModelStatus, ProviderStatusResponse
from app.routing.model_registry import ModelRegistry, get_model_registry


def test_registry_loads_verified_gemini_models():
    settings = Settings(
        configured_gemini_models="gemini-2.5-flash-lite,gemini-2.5-flash,gemini-2.5-pro",
        _env_file=None,
    )
    registry = ModelRegistry(settings=settings)
    models = registry.list_models()
    assert [m.model_id for m in models] == [
        "gemini-2.5-flash-lite",
        "gemini-2.5-flash",
        "gemini-2.5-pro",
    ]
    flash = registry.get_model("gemini-2.5-flash")
    assert flash is not None
    assert flash.context_window == 1_048_576
    assert flash.max_output_tokens == 65_536
    assert flash.pricing_status == "verified_standard_tier"
    assert flash.estimate_cost(1_000_000, 1_000_000) == 2.80


def test_registry_marks_unverified_model_as_unknown_without_guessing():
    settings = Settings(
        configured_gemini_models="gemini-future-unverified",
        _env_file=None,
    )
    registry = ModelRegistry(settings=settings)
    model = registry.get_model("gemini-future-unverified")
    assert model is not None
    assert model.pricing_status == "unknown"
    assert model.input_price_per_million is None
    assert model.output_price_per_million is None
    assert model.availability == "unknown"
    assert model.estimate_cost(1000, 1000) is None


def test_registry_applies_live_provider_status():
    settings = Settings(
        configured_gemini_models="gemini-2.5-flash-lite,gemini-2.5-pro",
        _env_file=None,
    )
    registry = ModelRegistry(settings=settings)
    status = ProviderStatusResponse(
        configured=True,
        connected=True,
        status="connected",
        configured_models=["gemini-2.5-flash-lite", "gemini-2.5-pro"],
        models=[
            ProviderModelStatus(
                model_id="gemini-2.5-flash-lite",
                available=True,
                verified_via_api=True,
                input_token_limit=1_048_576,
                output_token_limit=65_536,
            ),
            ProviderModelStatus(
                model_id="gemini-2.5-pro",
                available=False,
                verified_via_api=True,
            ),
        ],
    )
    registry.apply_provider_status(status)
    assert registry.get_model("gemini-2.5-flash-lite").availability == "available"
    assert registry.get_model("gemini-2.5-pro").availability == "unavailable"


def test_v1_models_and_api_models_endpoints():
    registry = ModelRegistry(settings=Settings(_env_file=None))
    app.dependency_overrides[get_model_registry] = lambda: registry
    try:
        client = TestClient(app)

        v1_resp = client.get("/v1/models")
        assert v1_resp.status_code == 200
        v1_data = v1_resp.json()
        assert v1_data["object"] == "list"
        ids = {item["id"] for item in v1_data["data"]}
        assert "modelpilot/auto" in ids
        assert "gemini-3.5-flash-lite" in ids
        assert "gemini-3.5-flash" in ids
        assert "gemini-3.1-pro-preview" in ids

        api_resp = client.get("/api/models")
        assert api_resp.status_code == 200
        api_data = api_resp.json()
        assert api_data["provider"] == "google-gemini"
        assert len(api_data["aliases"]) >= 4
        assert len(api_data["models"]) == 3
    finally:
        app.dependency_overrides.clear()
