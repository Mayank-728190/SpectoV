"""Emit ONE synthetic, real run for the offline browser test. No listeners or user database."""

import json
import tempfile
from pathlib import Path

from alembic import command
from alembic.config import Config
from fastapi.testclient import TestClient

from neuroroute.api import create_app
from neuroroute.config import Settings


def main() -> None:
    with tempfile.TemporaryDirectory() as root:
        url = "sqlite:///" + (Path(root) / "replay.db").as_posix()
        config = Config(
            str(Path(__file__).resolve().parents[1] / "backend/alembic.ini")
        )
        config.attributes["database_url"] = url
        command.upgrade(config, "head")
        app = create_app(
            Settings(database_url=url, api_token="", allow_external_models=False)
        )
        try:
            with TestClient(app) as client:
                ids = []
                for i, text in enumerate(
                    (
                        "Ruby paint is available. The badge rack is full. Expiry month for the pass is June.",
                        "The ruby badge expiry month is October.",
                    )
                ):
                    response = client.post(
                        "/api/v1/documents",
                        files={
                            "file": (f"source-{i}.txt", text.encode(), "text/plain")
                        },
                    )
                    response.raise_for_status()
                    ids.append(response.json()["document_id"])
                run = client.post(
                    "/api/v1/inference",
                    json={
                        "text": "Ruby badge expiry month",
                        "document_ids": ids,
                        "mode": "FAST",
                    },
                )
                run.raise_for_status()
                print(
                    json.dumps(
                        {
                            "analytics": client.get("/api/v1/analytics/summary").json(),
                            "run": client.get(
                                "/api/v1/runs/" + run.json()["run_id"]
                            ).json(),
                        }
                    )
                )
        finally:
            app.state.sessions.kw["bind"].dispose()


if __name__ == "__main__":
    main()
