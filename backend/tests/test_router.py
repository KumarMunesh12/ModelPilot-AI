import pytest
from fastapi.testclient import TestClient

from app.config import Settings
from app.main import app
from app.routing.model_registry import ModelRegistry
from app.routing.router import NoEligibleModelError, RoutingEngine, get_routing_engine
from app.schemas.task_plan import TaskExecutionPlan


def _make_plan(**overrides) -> TaskExecutionPlan:
    base = {
        "task_type": "code_explanation",
        "programming_language": "Python",
        "framework": None,
        "complexity_score": 2,
        "reasoning_required": "low",
        "context_required": "low",
        "risk_level": "low",
        "required_capabilities": ["code_explanation"],
        "estimated_input_tokens": 500,
        "estimated_output_tokens": 500,
        "explanation": "Simple coding explanation.",
    }
    base.update(overrides)
    return TaskExecutionPlan(**base)


def _make_engine() -> RoutingEngine:
    settings = Settings(
        configured_gemini_models="gemini-3.5-flash-lite,gemini-3.5-flash,gemini-3.1-pro-preview",
        _env_file=None,
    )
    return RoutingEngine(registry=ModelRegistry(settings=settings))


def test_routes_simple_task_to_lowest_cost_eligible_model():
    engine = _make_engine()
    decision = engine.route(task_plan=_make_plan(complexity_score=2))
    assert decision.selected_model == "gemini-3.5-flash-lite"
    assert decision.estimated_cost is not None
    assert "gemini-3.5-flash" in decision.fallback_models
    assert "lowest" in decision.reason.lower()


def test_never_selects_cheap_model_when_capabilities_or_complexity_unmet():
    engine = _make_engine()
    # Medium debugging task: flash-lite lacks 'debugging' and max_complexity=4
    med_plan = _make_plan(
        task_type="debugging",
        complexity_score=6,
        reasoning_required="medium",
        required_capabilities=["debugging", "code_generation"],
    )
    med_decision = engine.route(task_plan=med_plan)
    assert med_decision.selected_model == "gemini-3.5-flash"
    assert "gemini-3.1-pro-preview" in med_decision.fallback_models

    # Complex security + architecture task: only pro satisfies architecture + security_analysis + complexity 9
    complex_plan = _make_plan(
        task_type="backend_development",
        complexity_score=9,
        reasoning_required="high",
        risk_level="high",
        required_capabilities=["architecture", "security_analysis", "code_generation"],
    )
    complex_decision = engine.route(task_plan=complex_plan)
    assert complex_decision.selected_model == "gemini-3.1-pro-preview"
    assert complex_decision.fallback_models == []


def test_respects_budget_constraints_and_raises_when_exceeded():
    engine = _make_engine()
    plan = _make_plan(
        complexity_score=2,
        estimated_input_tokens=100_000,
        estimated_output_tokens=10_000,
    )
    # flash-lite cost: 0.1 * 0.30 + 0.01 * 2.50 = 0.055 USD
    decision = engine.route(task_plan=plan, budget_usd=0.06)
    assert decision.selected_model == "gemini-3.5-flash-lite"

    with pytest.raises(NoEligibleModelError) as exc_info:
        engine.route(task_plan=plan, budget_usd=0.001)
    assert len(exc_info.value.rejections) == 3
    assert any("exceeds budget" in " ".join(r.rejection_reasons) for r in exc_info.value.rejections)


def test_excludes_unavailable_models_and_checks_context_window():
    settings = Settings(
        configured_gemini_models="gemini-3.5-flash-lite,gemini-3.5-flash",
        _env_file=None,
    )
    registry = ModelRegistry(settings=settings)
    registry.get_model("gemini-3.5-flash-lite").availability = "unavailable"
    engine = RoutingEngine(registry=registry)

    decision = engine.route(task_plan=_make_plan(complexity_score=2))
    assert decision.selected_model == "gemini-3.5-flash"

    # Simulate tight context window
    registry.get_model("gemini-3.5-flash").context_window = 1000
    with pytest.raises(NoEligibleModelError):
        engine.route(task_plan=_make_plan(complexity_score=2, estimated_input_tokens=5000))


def test_route_task_endpoint_with_precompiled_plan():
    engine = _make_engine()
    app.dependency_overrides[get_routing_engine] = lambda: engine
    try:
        client = TestClient(app)
        resp = client.post(
            "/api/route-task",
            json={"task_plan": _make_plan(complexity_score=5, required_capabilities=["debugging"]).model_dump()},
        )
        assert resp.status_code == 200
        body = resp.json()
        assert body["selected_model"] == "gemini-3.5-flash"
        assert body["complexity"] == 5
        assert body["task_plan"]["complexity_score"] == 5
    finally:
        app.dependency_overrides.clear()
