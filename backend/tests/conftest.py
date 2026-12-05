from pathlib import Path

import pytest
from alembic import command
from alembic.config import Config
from fastapi.testclient import TestClient

from neuroroute.api import create_app
from neuroroute.config import Settings


@pytest.fixture
def app(tmp_path: Path):
    url = "sqlite:///" + (tmp_path / "test.db").as_posix()
    config = Config(str(Path(__file__).parents[1] / "alembic.ini"))
    config.attributes["database_url"] = url
    command.upgrade(config, "head")
    return create_app(Settings(database_url=url, api_token="", _env_file=None))


@pytest.fixture
def client(app):
    with TestClient(app) as client:
        yield client
