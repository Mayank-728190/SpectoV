"""Owner-isolated latency learning from real component timings; no quality labels inferred."""

import math
from collections import defaultdict

from sqlalchemy import select
from sqlalchemy.orm import Session, sessionmaker

from neuroroute.contracts import ComponentSpec, LatencyEstimate
from neuroroute.db import Event, Run

TIMING_VERSION = "component-wall-v2"
WINDOW_RUNS = 32
MIN_SAMPLES = 5


def estimate(prior: float, samples: list[float]) -> LatencyEstimate:
    observed = sorted(s for s in samples if math.isfinite(s) and s >= 0)
    n = len(observed)
    p90 = observed[math.ceil(0.9 * n) - 1] if n else None
    use_history = n >= MIN_SAMPLES and p90 is not None
    # Shrink sparse samples toward the registry. Do not discount the prior by more
    # than half; per-call measurements exclude scheduling and database event commits.
    prediction = (
        max(prior / 2, (8 * prior + n * p90) / (8 + n))
        if use_history and p90 is not None
        else prior
    )
    return LatencyEstimate(
        prior_ms=prior,
        samples=n,
        observed_p90_ms=p90,
        estimated_ms=prediction,
        basis="recent_p90" if use_history else "prior",
    )


class LatencyHistory:
    def __init__(self, sessions: sessionmaker[Session], enabled: bool = True) -> None:
        self.sessions, self.enabled = sessions, enabled

    def snapshot(
        self, owner: str, registry: dict[str, ComponentSpec]
    ) -> dict[str, LatencyEstimate]:
        samples: dict[str, list[float]] = defaultdict(list)
        if self.enabled:
            recent = (
                select(Run.id)
                .where(Run.owner_id == owner, Run.status.in_(("completed", "abstained", "failed")))
                .order_by(Run.created_at.desc(), Run.id.desc())
                .limit(WINDOW_RUNS)
            )
            data = Event.payload["data"]
            query = select(data["component"].as_string(), data["latency_ms"].as_float()).where(
                Event.run_id.in_(recent),
                Event.payload["type"].as_string() == "node_completed",
                data["timing_version"].as_string() == TIMING_VERSION,
                data["status"].as_string() == "completed",
            )
            with self.sessions() as session:
                for component, duration in session.execute(query):
                    if component in registry and duration is not None:
                        samples[component].append(duration)
        return {
            name: estimate(spec.predicted_latency_ms, samples[name])
            for name, spec in registry.items()
        }
