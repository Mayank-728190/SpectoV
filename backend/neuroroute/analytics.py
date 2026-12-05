"""Owner-scoped summary; never loads prompts, answers, citations or full traces."""

import math
from collections import Counter, deque
from typing import Any

from sqlalchemy import select
from sqlalchemy.orm import Session

from neuroroute.db import Run


def summary(session: Session, owner: str) -> dict[str, Any]:
    counts: Counter[str] = Counter()
    latencies: list[float] = []
    known_cost, unknown_cost, escalations = 0.0, 0, 0
    recent: deque[dict[str, Any]] = deque(maxlen=30)
    query = (
        select(
            Run.id,
            Run.status,
            Run.result["total_latency_ms"].as_float(),
            Run.result["actual_cost_usd"].as_float(),
            Run.result["escalations"],
        )
        .where(Run.owner_id == owner)
        .order_by(Run.created_at, Run.id)
    )
    for run_id, status, latency, cost, attempts in session.execute(
        query.execution_options(yield_per=128)
    ):
        counts[status] += 1
        recent.append({"run_id": run_id, "status": status, "latency_ms": latency})
        if status in {"failed", "abstained", "completed"}:
            if latency is not None:
                latencies.append(latency)
            if cost is None:
                unknown_cost += 1
            else:
                known_cost += cost
            escalations += len(attempts or [])
    latencies.sort()
    finished = sum(counts[s] for s in ("failed", "abstained", "completed"))
    return {
        "request_count": counts.total(),
        "finished_count": finished,
        "failed_count": counts["failed"],
        "abstained_count": counts["abstained"],
        "measured_latency_runs": len(latencies),
        "average_latency_ms": sum(latencies) / len(latencies) if latencies else None,
        "p95_latency_ms": latencies[math.ceil(0.95 * len(latencies)) - 1] if latencies else None,
        "known_provider_cost_usd": known_cost,
        "provider_cost_usd": known_cost if finished and not unknown_cost else None,
        "unknown_cost_runs": unknown_cost,
        "escalation_count": escalations,
        "execution_mode": "local-deterministic",
        "quality_calibrated": False,
        "recent": list(recent),
    }
