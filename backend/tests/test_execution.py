import asyncio
from time import perf_counter

import pytest

from neuroroute.analysis import InputAnalyzer
from neuroroute.budget import RunBudget
from neuroroute.contracts import InferenceRequest
from neuroroute.db import User
from neuroroute.planning import PolicyError


async def test_runtime_deadline_stops_before_node(app):
    service = app.state.service
    request = InferenceRequest(text="2+2")
    selection = service.preview(request, "owner")
    events = []

    async def emit(kind, data):
        events.append(kind)

    with pytest.raises(PolicyError, match="Deadline"):
        await service.executor.execute(
            selection.selected,
            request,
            InputAnalyzer().analyze(request),
            "owner",
            emit,
            RunBudget(request.budget_usd, perf_counter() - 1),
        )
    assert "node_started" not in events


def test_registry_cost_cannot_be_underreported(app):
    service = app.state.service
    request = InferenceRequest(text="2+2", budget_usd=0)
    plan = service.preview(request, "owner").selected
    service.planner.registry["calculator"].predicted_cost_usd = 1
    with pytest.raises(PolicyError, match="Registry cost"):
        service.planner.validator.validate(plan, request)


def test_unavailable_component_and_context_overflow(app):
    service = app.state.service
    request = InferenceRequest(text="2+2")
    plan = service.preview(request, "owner").selected
    service.planner.registry["calculator"].available = False
    with pytest.raises(PolicyError, match="Unavailable"):
        service.planner.validator.validate(plan, request)
    service.planner.registry["calculator"].available = True
    service.planner.registry["calculator"].max_context_tokens = 0
    with pytest.raises(PolicyError, match="context window"):
        service.planner.validator.validate(plan, request)


async def test_provider_like_timeout_controlled_abstention(app, monkeypatch):
    service = app.state.service
    with app.state.sessions() as session:
        session.add(User(id="timeout-owner"))
        session.commit()
    original = service.executor.component

    async def slow(component, *args):
        if component == "calculator":
            await asyncio.sleep(0.05)
        return await original(component, *args)

    monkeypatch.setattr(service.executor, "component", slow)
    service.planner.registry["calculator"].timeout_ms = 1
    result = await service.run(InferenceRequest(text="2+2"), "timeout-owner")
    assert result["status"] == "abstained"
    assert result["traces"][0]["status"] == "failed"
