import json
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[2]


@pytest.mark.parametrize("name", ["local-smoke-verified", "grounding-before", "grounding-after"])
def test_reports_are_measured_archives_not_live_analytics(client, name):
    response = client.get(f"/api/v1/benchmarks/{name}")
    assert response.status_code == 200
    source = ROOT / f"benchmarks/reports/{name}.json"
    assert response.json() == json.loads(source.read_text(encoding="utf-8"))
    assert {r["id"] for r in client.get("/api/v1/benchmarks").json()} >= {name}
    assert client.get("/api/v1/analytics/summary").json()["request_count"] == 0


def test_arbitrary_files_are_not_exposed(client):
    assert client.get("/api/v1/benchmarks/.env").status_code == 404
    assert client.get("/api/v1/benchmarks/not-a-report").status_code == 404
    assert client.get("/api/v1/benchmarks/grounding-after?format=csv").status_code == 404
    assert (
        client.get("/api/v1/benchmarks/local-smoke-verified?format=csv")
        .headers["content-type"]
        .startswith("text/csv")
    )
