import math

import pytest

from neuroroute.admission import WindowLimiter
from neuroroute.analysis import BaselineEstimator, InputAnalyzer
from neuroroute.contracts import InferenceRequest
from neuroroute.forecast import LatencyHistory, estimate
from neuroroute.planning import CandidatePlanner, default_registry


def test_history_is_from_real_scoped_component_measurements(client, app):
    samples = []
    for _ in range(5):
        run = client.post("/api/v1/inference", json={"text": "1/3"}).json()
        samples.extend(t["latency_ms"] for t in run["traces"] if t["component"] == "calculator")
    plan = client.post("/api/v1/plans/preview", json={"text": "1/3"}).json()
    basis = plan["latency_basis"]["calculator"]
    assert (
        basis["samples"] == 5
        and basis["observed_p90_ms"] == sorted(samples)[math.ceil(0.9 * 5) - 1]
    )
    assert basis["basis"] == "recent_p90" and basis["estimated_ms"] != basis["prior_ms"]
    service = app.state.service
    assert (
        service.history.snapshot("other-user", service.planner.registry)["calculator"].samples == 0
    )
    frozen = LatencyHistory(app.state.sessions, enabled=False)
    assert (
        frozen.snapshot("local-development-user", service.planner.registry)["calculator"].basis
        == "prior"
    )


def test_feedback_can_change_winner_without_mutating_registry():
    registry = default_registry()
    planner = CandidatePlanner(registry)
    request = InferenceRequest(
        text="Shelf number", document_ids=["a"], mode="QUALITY", deadline_ms=40
    )
    analysis = InputAnalyzer().analyze(request)
    complexity = BaselineEstimator().estimate(analysis)
    initial = planner.plan(request, analysis, complexity)
    assert any(n.component == "rerank" for n in initial.selected.nodes)
    # Controlled test inputs, not benchmark measurements.
    delayed = planner.plan(
        request, analysis, complexity, history={"rerank": estimate(7, [120.0] * 8)}
    )
    assert not any(n.component == "rerank" for n in delayed.selected.nodes)
    assert any(not c.accepted and "deadline" in c.reason for c in delayed.candidates)
    assert registry["rerank"].predicted_latency_ms == 7


def test_forecast_warmup_and_noise_bounds():
    assert estimate(5, [1.0, -1.0, math.nan, math.inf]).samples == 1
    assert estimate(5, [1.0] * 4).estimated_ms == 5
    assert estimate(5, [0.0] * 40).estimated_ms == 2.5


def test_window_limits_memory_and_refills():
    limiter = WindowLimiter(count=2, seconds=10, max_peers=1)
    assert limiter.retry_after("a", 0) == 0
    assert limiter.retry_after("a", 1) == 0
    assert limiter.retry_after("a", 2) == 8
    assert limiter.retry_after("b", 5) > 0
    assert limiter.retry_after("b", 11) == 0
    assert list(limiter.peers) == ["b"]


@pytest.mark.parametrize("payload", [{"text": " "}, {"text": "2+2", "unrecognized": True}])
def test_invalid_requests_have_no_side_effects(client, payload):
    assert client.post("/api/v1/inference", json=payload).status_code == 422
    assert client.get("/api/v1/analytics/summary").json()["request_count"] == 0
