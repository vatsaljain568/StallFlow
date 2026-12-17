import pytest
from pydantic import ValidationError

from tests.conftest import make_settings

PRODUCTION = {
    "app_env": "production",
    "public_origin": "https://stallflow.example",
    "session_secret": "x" * 32,
    "cognito_region": "ap-south-1",
    "cognito_user_pool_id": "pool",
    "cognito_client_id": "client",
}


def test_complete_production_settings_are_accepted():
    assert make_settings(**PRODUCTION).app_env == "production"


@pytest.mark.parametrize(
    "override",
    [
        {"dev_auth_enabled": True},
        {"dev_auth_public_key": "key.pem"},
        {"public_origin": "http://stallflow.example"},
        {"session_secret": "short"},
        {"cognito_region": None},
        {"cognito_user_pool_id": None},
        {"cognito_client_id": None},
        {"client_origins": "*"},
    ],
)
def test_production_refuses_unsafe_settings(override):
    with pytest.raises(ValidationError):
        make_settings(**{**PRODUCTION, **override})


def test_app_env_has_no_default(monkeypatch):
    from app.core.config import Settings

    monkeypatch.delenv("APP_ENV", raising=False)
    with pytest.raises(ValidationError):
        Settings(_env_file=None, database_url="postgresql+psycopg://a@b/c")


def test_secrets_are_not_shown_in_repr():
    shown = repr(make_settings(session_secret="do-not-print-me-1234567890123456"))
    assert "do-not-print-me" not in shown
    assert "stallflow_local" not in shown
