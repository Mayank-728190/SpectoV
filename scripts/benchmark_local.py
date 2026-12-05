"""Measured local-component comparison. Never calls a paid model."""

import argparse
import asyncio
import csv
import hashlib
import importlib.metadata
import json
import math
import platform
import random
import statistics
import tempfile
from datetime import UTC, datetime
from pathlib import Path
from time import perf_counter
from uuid import uuid4

from alembic import command
from alembic.config import Config

from neuroroute.contracts import InferenceRequest, Plan, Selection
from neuroroute.db import Chunk, Document, User, session_factory
from neuroroute.planning import CandidatePlanner, critical_path, default_registry, shape
from neuroroute.service import InferenceService

ROOT = Path(__file__).resolve().parents[1]


def fixed_plan() -> Selection:
    nodes = shape(True, 8)
    return Selection(
        selected=Plan(
            id=str(uuid4()),
            nodes=nodes,
            policy_version="fixed-tools-v2",
            predicted_quality=0.5,
            predicted_cost_usd=0,
            predicted_latency_ms=critical_path(nodes, default_registry()),
            rationale="Local fixed full-component baseline; not a strong-model baseline",
        ),
        candidates=[],
    )


async def benchmark(repeats: int) -> dict:
    dataset = ROOT / "benchmarks/datasets/local-smoke.jsonl"
    cases = [json.loads(line) for line in dataset.read_text().splitlines() if line]
    rows = []
    with tempfile.TemporaryDirectory() as directory:
        url = "sqlite:///" + (Path(directory) / "benchmark.db").as_posix()
        config = Config(str(ROOT / "backend/alembic.ini"))
        config.attributes["database_url"] = url
        command.upgrade(config, "head")
        sessions = session_factory(url)
        with sessions() as session:
            session.add(User(id="benchmark-local"))
            session.flush()
            for case in cases:
                if "document" in case:
                    doc = Document(
                        owner_id="benchmark-local",
                        filename=case["id"],
                        mime="text/plain",
                    )
                    session.add(doc)
                    session.flush()
                    session.add(
                        Chunk(document_id=doc.id, position=0, text=case["document"])
                    )
                    case["document_ids"] = [doc.id]
            session.commit()
        service = InferenceService(
            sessions, CandidatePlanner(default_registry()), use_latency_history=False
        )
        jobs = [
            (repeat, case, policy)
            for repeat in range(repeats)
            for case in cases
            for policy in ("fixed_full_local", "adaptive_local")
        ]
        random.Random(2026).shuffle(jobs)
        for repeat, case, policy in jobs:
            request = InferenceRequest(
                text=case["text"], document_ids=case.get("document_ids", [])
            )
            started = perf_counter()
            forced = fixed_plan() if policy == "fixed_full_local" else None
            result = await service.run(request, "benchmark-local", forced=forced)
            elapsed = (perf_counter() - started) * 1000
            correct = result["status"] == case.get("expected_status", "completed")
            if "expected" in case:
                correct = correct and result["answer"] == case["expected"]
            rows.append(
                {
                    "case_id": case["id"],
                    "category": case["category"],
                    "repeat": repeat,
                    "policy": policy,
                    "correct": correct,
                    "status": result["status"],
                    "wall_latency_ms": elapsed,
                    "provider_cost_usd": result.get("actual_cost_usd"),
                    "component_calls": len(result.get("traces", [])),
                    "failed_components": sum(
                        t["status"] == "failed" for t in result.get("traces", [])
                    ),
                    "escalations": len(result.get("escalations", [])),
                }
            )
        # Dispose pooled SQLite handles so Windows can delete the temporary directory.
        sessions.kw["bind"].dispose()
    summary = {}
    for policy in ("fixed_full_local", "adaptive_local"):
        subset = [row for row in rows if row["policy"] == policy]
        times = sorted(row["wall_latency_ms"] for row in subset)
        summary[policy] = {
            "runs": len(subset),
            "fixture_task_success": sum(r["correct"] for r in subset) / len(subset),
            "mean_latency_ms": statistics.mean(times),
            "median_latency_ms": statistics.median(times),
            "p95_latency_ms": times[math.ceil(len(times) * 0.95) - 1],
            "mean_component_calls": statistics.mean(
                r["component_calls"] for r in subset
            ),
            "failed_component_calls": sum(r["failed_components"] for r in subset),
            "escalation_rate": sum(r["escalations"] > 0 for r in subset) / len(subset),
            "provider_cost_usd": (
                sum(r["provider_cost_usd"] for r in subset)
                if all(r["provider_cost_usd"] is not None for r in subset)
                else None
            ),
        }
    source_hash = hashlib.sha256()
    for path in sorted((ROOT / "backend/neuroroute").glob("*.py")):
        source_hash.update(path.read_bytes())
    return {
        "schema_version": 1,
        "generated_at": datetime.now(UTC).isoformat(),
        "scope": "Synthetic local-component smoke fixtures, NOT an LLM benchmark",
        "dataset_sha256": hashlib.sha256(dataset.read_bytes()).hexdigest(),
        "source_sha256": source_hash.hexdigest(),
        "examples": len(cases),
        "repeats": repeats,
        "seed": 2026,
        "policy_version": "evidence-routing-v2",
        "latency_feedback": "disabled to prevent cross-policy timing leakage",
        "environment": {
            "python": platform.python_version(),
            "platform": platform.platform(),
            "langgraph": importlib.metadata.version("langgraph"),
        },
        "measurement": "perf_counter around planning plus complete service execution, persistence, "
        "escalations, failed attempts and final event commits. No artificial delays.",
        "limitations": [
            "30 smoke fixtures, mostly arithmetic, not held-out general AI evaluation",
            "Shared local deterministic components and evaluator; no live model executed",
            "Fixed full-component baseline intentionally always invokes every local component",
            "No monetary savings claim: provider charges zero, CPU/infrastructure not priced",
            "Latency is host-dependent; no statistical significance claim",
            "Brier/ECE unavailable: quality scores have not been calibrated",
            "Official strong-model and static-small-first baselines NOT implemented or run",
        ],
        "summary": summary,
        "rows": rows,
    }


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--repeats", type=int, default=3)
    parser.add_argument(
        "--output", type=Path, default=ROOT / "benchmarks/reports/local-smoke.json"
    )
    args = parser.parse_args()
    if args.repeats < 1:
        parser.error("repeats must be positive")
    csv_path = args.output.with_suffix(".csv")
    if args.output.exists() or csv_path.exists():
        parser.error("Refusing to overwrite evidence; choose a new --output filename")
    report = asyncio.run(benchmark(args.repeats))
    args.output.parent.mkdir(parents=True, exist_ok=True)
    args.output.write_text(json.dumps(report, indent=2) + "\n", encoding="utf-8")
    with csv_path.open("w", newline="", encoding="utf-8") as file:
        writer = csv.DictWriter(file, fieldnames=list(report["rows"][0]))
        writer.writeheader()
        writer.writerows(report["rows"])
    print(json.dumps(report["summary"], indent=2))


if __name__ == "__main__":
    main()
