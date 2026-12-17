import os

import pytest
from fastapi.testclient import TestClient

from app.config import Settings

TEST_DATABASE_URL = os.environ.get(
    "TEST_DATABASE_URL",
    "postgresql+psycopg://stallflow:stallflow_local@127.0.0.1:5432/stallflow_test",
)
UNREACHABLE_URL = "postgresql+psycopg://nobody:nothing@127.0.0.1:1/none_test"


def make_settings(**overrides) -> Settings:
    values = {"app_env": "test", "database_url": TEST_DATABASE_URL, **overrides}
    return Settings(_env_file=None, **values)


@pytest.fixture
def settings() -> Settings:
    return make_settings()


@pytest.fixture
def client(settings):
    from app.main import create_app

    with TestClient(create_app(settings), raise_server_exceptions=False) as test_client:
        yield test_client
