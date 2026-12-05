"""Run after Alembic migrations against a disposable PostgreSQL instance."""

from fastapi.testclient import TestClient
from sqlalchemy import text
from neuroroute.api import create_app
from neuroroute.config import Settings

settings = Settings(api_token="")
assert settings.database_url.startswith("postgresql")
app = create_app(settings)
with app.state.sessions() as session:
    session.execute(text("CREATE EXTENSION IF NOT EXISTS vector"))
    session.commit()
with TestClient(app) as client:
    assert client.get("/ready").status_code == 200
    result = client.post("/api/v1/inference", json={"text": "7 * (8 + 2)"}).json()
    assert result["answer"] == "70", result
    stored = client.get("/api/v1/runs/" + result["run_id"]).json()
    assert stored["result"]["answer"] == "70"
    assert stored["events"][-1]["type"] == "run_completed"
print(
    "PostgreSQL migration, pgvector extension, inference and audit persistence passed."
)
