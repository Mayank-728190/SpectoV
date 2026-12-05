import asyncio
import json

import pytest
from sqlalchemy import select
from sqlalchemy.exc import OperationalError

from neuroroute.contracts import InferenceRequest
from neuroroute.db import Event, Run, User
from neuroroute.streaming import stream_run


@pytest.mark.parametrize("endpoint", ["/api/v1/inference", "/api/v1/inference/stream"])
def test_preflight_plans_and_authorizes_once(client, app, monkeypatch, endpoint):
    planner = app.state.service.planner
    original = planner.plan
    calls = []

    def observed(*args, **kwargs):
        calls.append(1)
        return original(*args, **kwargs)

    monkeypatch.setattr(planner, "plan", observed)
    assert client.post(endpoint, json={"text": "2+3"}).status_code == 200
    assert calls == [1]
    assert (
        client.post(endpoint, json={"text": "2+3", "document_ids": ["not-owned"]}).status_code
        == 404
    )


async def test_stream_closes_on_early_producer_error():
    async def producer(sink):
        await sink("run_started", {"run_id": "run", "seq": 1, "type": "run_started", "data": {}})
        raise RuntimeError("private database detail")

    async with asyncio.timeout(2):
        frames = [s async for s in stream_run("run", producer)]
    assert len(frames) == 2
    assert "id: 2" in frames[-1] and "run_failed" in frames[-1]
    assert "private database detail" not in frames[-1] and "unknown" in frames[-1]


async def test_stream_disconnect_cancels_producer():
    stopped = asyncio.Event()

    async def producer(sink):
        try:
            await sink("run_started", {"run_id": "id", "seq": 1, "type": "run_started", "data": {}})
            await asyncio.Event().wait()
        finally:
            stopped.set()

    stream = stream_run("id", producer)
    assert "run_started" in await anext(stream)
    await stream.aclose()
    assert stopped.is_set()


def test_stream_db_error_before_run_has_terminal_event(client, app, monkeypatch):
    async def fail(*args):
        raise OperationalError("secret", {}, RuntimeError())

    monkeypatch.setattr(app.state.service, "run_prepared", fail)
    response = client.post("/api/v1/inference/stream", json={"text": "2+3"})
    lines = [json.loads(s[6:]) for s in response.text.splitlines() if s.startswith("data: ")]
    assert len(lines) == 1 and lines[0]["seq"] == 1
    assert lines[0]["data"]["durability"] == "unknown" and "secret" not in response.text


async def test_cancel_persists_terminal_event_and_partial_trace(app, monkeypatch):
    with app.state.sessions.begin() as s:
        s.add(User(id="owner"))
    service = app.state.service
    original = service.executor.component
    active = asyncio.Event()

    async def component(name, *args):
        if name == "answer":
            active.set()
            await asyncio.Event().wait()
        return await original(name, *args)

    monkeypatch.setattr(service.executor, "component", component)
    prepared = service.prepare(InferenceRequest(text="6*7"), "owner")
    task = asyncio.create_task(service.run_prepared(prepared))
    await asyncio.wait_for(active.wait(), timeout=3)
    task.cancel()
    with pytest.raises(asyncio.CancelledError):
        await task
    with app.state.sessions() as s:
        run = s.get_one(Run, prepared.id)
        events = list(s.scalars(select(Event).where(Event.run_id == run.id).order_by(Event.seq)))
        assert run.status == "failed" and run.result["error"] == "cancelled"
        assert any(t["component"] == "calculator" for t in run.result["traces"])
        assert (
            events[-1].payload["data"] == run.result and events[-1].payload["type"] == "run_failed"
        )
        assert [e.seq for e in events] == list(range(1, len(events) + 1))


def test_analytics_includes_failures_excludes_other_users_and_unknown_charges(client, app):
    empty = client.get("/api/v1/analytics/summary").json()
    assert empty["request_count"] == 0 and empty["p95_latency_ms"] is None
    with app.state.sessions.begin() as s:
        s.add(User(id="other"))
        s.flush()
        for owner, status, ms, cost in [
            ("local-development-user", "completed", 10, 0.1),
            ("local-development-user", "failed", 200, None),
            ("other", "completed", 5000, 9.0),
        ]:
            s.add(
                Run(
                    owner_id=owner,
                    status=status,
                    request={},
                    result={"total_latency_ms": ms, "actual_cost_usd": cost, "escalations": []},
                )
            )
    data = client.get("/api/v1/analytics/summary").json()
    assert data["request_count"] == data["finished_count"] == 2 and data["failed_count"] == 1
    assert data["average_latency_ms"] == 105 and data["p95_latency_ms"] == 200
    assert data["known_provider_cost_usd"] == 0.1 and data["provider_cost_usd"] is None
    assert data["unknown_cost_runs"] == 1
