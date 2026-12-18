import os
import uuid
from datetime import UTC, datetime, timedelta

import jwt
import pytest
from cryptography.hazmat.primitives import serialization
from cryptography.hazmat.primitives.asymmetric import rsa
from fastapi.testclient import TestClient
from sqlalchemy import text

from app.core.config import Settings

TEST_DATABASE_URL = os.environ.get(
    "TEST_DATABASE_URL",
    "postgresql+psycopg://stallflow:stallflow_local@127.0.0.1:5432/stallflow_test",
)
UNREACHABLE_URL = "postgresql+psycopg://nobody:nothing@127.0.0.1:1/none_test"


KEY = rsa.generate_private_key(public_exponent=65537, key_size=2048)
ORIGIN = "http://testserver"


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


@pytest.fixture(scope="session")
def public_key_path(tmp_path_factory):
    path = tmp_path_factory.mktemp("keys") / "public.pem"
    path.write_bytes(
        KEY.public_key().public_bytes(
            serialization.Encoding.PEM, serialization.PublicFormat.SubjectPublicKeyInfo
        )
    )
    return str(path)


@pytest.fixture(scope="session")
def migrated():
    from app.cli.reset_test_db import reset_test_database

    reset_test_database(make_settings())


@pytest.fixture
def db(migrated):
    """An empty migrated database."""
    from app.core.db import make_engine

    engine = make_engine(TEST_DATABASE_URL)
    with engine.begin() as connection:
        tables = connection.scalars(
            text(
                "select tablename from pg_tables where schemaname = 'public' "
                "and tablename <> 'alembic_version'"
            )
        ).all()
        if tables:
            names = ", ".join(f'"{name}"' for name in tables)
            connection.execute(text(f"truncate {names} cascade"))
    yield engine
    engine.dispose()


def organiser_token(subject="alice", key=KEY, **claims):
    now = datetime.now(UTC)
    payload = {
        "sub": subject,
        "iss": "stallflow-dev",
        "client_id": "stallflow-dev-client",
        "token_use": "access",
        "iat": now,
        "exp": now + timedelta(minutes=10),
        **claims,
    }
    return jwt.encode(payload, key, algorithm="RS256")


def bearer(subject="alice"):
    return {"Authorization": f"Bearer {organiser_token(subject)}"}


def event_body(**overrides):
    start = datetime.now(UTC).replace(microsecond=0) + timedelta(days=7)
    body = {
        "name": "Winter Fest (synthetic)",
        "location": "Demo venue",
        "setup_start_at": start.isoformat(),
        "load_in_end_at": (start + timedelta(hours=3)).isoformat(),
        "opening_at": (start + timedelta(hours=4)).isoformat(),
        "end_at": (start + timedelta(hours=12)).isoformat(),
        "base_fee_paise": 500000,
        "arrival_buffer_min": 5,
        "is_synthetic": True,
    }
    return {**body, **overrides}


class Api:
    """Small helpers over the real HTTP API."""

    def __init__(self, app):
        self.app = app
        self.http = TestClient(app, raise_server_exceptions=False)

    def participant(self):
        return TestClient(self.app, raise_server_exceptions=False)

    def event(self, user="alice", stage="ONBOARDING", **overrides):
        response = self.http.post(
            "/api/v1/events", json=event_body(**overrides), headers=bearer(user)
        )
        assert response.status_code == 201, response.text
        event = response.json()
        if stage == "ONBOARDING":
            response = self.http.post(
                f"/api/v1/events/{event['id']}/transition",
                json={"target_stage": stage, "expected_revision": event["planning_revision"]},
                headers=bearer(user),
            )
            assert response.status_code == 200, response.text
            event = response.json()
        return event

    def subject(self, event_id, kind):
        """Synthetic vendor or volunteer row; onboarding APIs arrive in Task 4."""
        from app.modules.participants.models import Vendor, Volunteer

        model = Vendor if kind == "VENDOR" else Volunteer
        row = model(id=uuid.uuid4(), event_id=uuid.UUID(event_id), name=f"Demo {kind.title()}")
        with self.app.state.sessions.begin() as session:
            session.add(row)
        return str(row.id)

    def invite(self, event_id, kind, subject_id, user="alice", **extra):
        return self.http.post(
            f"/api/v1/events/{event_id}/invitations",
            json={"subject_type": kind, "subject_id": subject_id, **extra},
            headers=bearer(user),
        )

    def sign_in(self, event_id, kind, subject_id=None, user="alice"):
        """Invite and redeem; returns (client, mutation headers, subject_id)."""
        subject_id = subject_id or self.subject(event_id, kind)
        token = self.invite(event_id, kind, subject_id, user).json()["token"]
        client = self.participant()
        response = client.post(
            "/api/v1/auth/invitations/exchange", json={"token": token}, headers={"Origin": ORIGIN}
        )
        assert response.status_code == 200, response.text
        headers = {"Origin": ORIGIN, "X-CSRF-Token": response.json()["csrf_token"]}
        return client, headers, subject_id


@pytest.fixture
def api(db, public_key_path):
    from app.main import create_app

    app = create_app(
        make_settings(
            dev_auth_enabled=True,
            dev_auth_public_key=public_key_path,
            session_secret="t" * 32,
            public_origin=ORIGIN,
        )
    )
    helper = Api(app)
    with helper.http:
        yield helper
