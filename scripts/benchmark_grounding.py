"""Compare document answers with exact labeled quotes and source IDs via the real API.

In-process only: isolated, migrated temporary SQLite database; no sockets or model calls.
Use the SAME runner/dataset on both revisions. Upload time is excluded from wall latency.
"""

import argparse
import hashlib
import json
import math
import platform
import statistics
import tempfile
from datetime import UTC, datetime
from pathlib import Path
from time import perf_counter
from typing import Any

from alembic import command
from alembic.config import Config
from fastapi.testclient import TestClient

from neuroroute.api import create_app
from neuroroute.config import Settings

ROOT = Path(__file__).resolve().parents[1]
DATA = ROOT / "benchmarks/datasets/grounding-diagnostics.jsonl"


def measure() -> dict[str, Any]:
    cases = [json.loads(line) for line in DATA.read_text(encoding="utf-8").splitlines()]
    rows = []
    with tempfile.TemporaryDirectory() as directory:
        url = "sqlite:///" + (Path(directory) / "grounding.db").as_posix()
        config = Config(str(ROOT / "backend/alembic.ini"))
        config.attributes["database_url"] = url
        command.upgrade(config, "head")
        app = create_app(
            Settings(database_url=url, api_token="", allow_external_models=False)
        )
        try:
            with TestClient(app) as client:
                for case in cases:
                    ids = []
                    for index, document in enumerate(case["docs"]):
                        response = client.post(
                            "/api/v1/documents",
                            files={
                                "file": (
                                    f"{case['id']}-{index}.txt",
                                    document.encode(),
                                    "text/plain",
                                )
                            },
                        )
                        response.raise_for_status()
                        ids.append(response.json()["document_id"])
                    start = perf_counter()
                    response = client.post(
                        "/api/v1/inference",
                        json={
                            "text": case["query"],
                            "document_ids": ids,
                            "mode": "FAST",
                            "budget_usd": 0,
                            "allow_external": False,
                        },
                    )
                    elapsed = 1000 * (perf_counter() - start)
                    response.raise_for_status()
                    run = response.json()
                    source = case["source"]
                    if source is None:
                        success = run["status"] == "abstained" and not run.get(
                            "citations"
                        )
                    else:
                        success = (
                            run["status"] == "completed"
                            and run["answer"] == case["quote"]
                            and {ref["document_id"] for ref in run["citations"]}
                            == {ids[source]}
                        )
                    rows.append(
                        {
                            "case_id": case["id"],
                            "category": case["kind"],
                            "status": run["status"],
                            "correct": success,
                            "answer": run["answer"],
                            "wall_latency_ms": elapsed,
                            "components": len(run.get("traces", [])),
                            "attempts": len(run.get("plans", [])),
                            "policy": run["plans"][0]["policy_version"],
                        }
                    )
        finally:
            app.state.sessions.kw["bind"].dispose()
    times = sorted(row["wall_latency_ms"] for row in rows)
    source_hash = hashlib.sha256()
    for path in sorted((ROOT / "backend/neuroroute").glob("*.py")):
        source_hash.update(path.name.encode())
        source_hash.update(path.read_bytes())
    return {
        "scope": "Local labeled diagnostic fixtures; not a held-out accuracy or LLM benchmark",
        "dataset_sha256": hashlib.sha256(DATA.read_bytes()).hexdigest(),
        "source_sha256": source_hash.hexdigest(),
        "generated_at": datetime.now(UTC).isoformat(),
        "python": platform.python_version(),
        "platform": platform.platform(),
        "mode": "FAST",
        "scoring": "Whole answer equals target quote AND correct source document, "
        "or explicit abstention without citations for unsupported queries.",
        "summary": {
            "correct": sum(row["correct"] for row in rows),
            "examples": len(rows),
            "median_ms": statistics.median(times),
            "p95_ms": times[math.ceil(0.95 * len(times)) - 1],
            "escalated": sum(row["attempts"] > 1 for row in rows),
        },
        "rows": rows,
    }


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--output", type=Path, required=True)
    args = parser.parse_args()
    if args.output.exists():
        parser.error("Choose a new filename; existing evidence is never overwritten.")
    report = measure()
    args.output.parent.mkdir(parents=True, exist_ok=True)
    with args.output.open("x", encoding="utf-8") as out:
        out.write(json.dumps(report, indent=2) + "\n")
    print(json.dumps(report["summary"], indent=2))
