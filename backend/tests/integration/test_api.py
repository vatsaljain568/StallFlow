from fastapi.testclient import TestClient

from app.main import create_app
from tests.conftest import UNREACHABLE_URL, make_settings
from tests.unit.test_config import PRODUCTION


def test_liveness(client):
    response = client.get("/api/v1/health/live")
    assert response.status_code == 200
    assert response.json() == {"status": "ok"}
    assert response.headers["X-Request-ID"]


def test_readiness_with_database(client):
    response = client.get("/api/v1/health/ready")
    assert response.status_code == 200
    assert response.json() == {"status": "ready"}


def test_readiness_without_database_is_503_and_leaks_nothing():
    app = create_app(make_settings(database_url=UNREACHABLE_URL))
    with TestClient(app) as client:
        response = client.get("/api/v1/health/ready")
    assert response.status_code == 503
    assert response.json()["error"]["code"] == "DEPENDENCY_UNAVAILABLE"
    assert "nobody" not in response.text and "127.0.0.1" not in response.text


def test_unknown_route_uses_error_envelope(client):
    response = client.get("/api/v1/nope")
    error = response.json()["error"]
    assert response.status_code == 404
    assert error["code"] == "NOT_FOUND"
    assert error["request_id"] == response.headers["X-Request-ID"]


def test_validation_error_uses_envelope_without_echoing_input(settings):
    app = create_app(settings)

    @app.get("/probe")
    def probe(number: int):
        return number

    with TestClient(app) as client:
        response = client.get("/probe?number=secretvalue")
    assert response.status_code == 422
    assert response.json()["error"]["code"] == "VALIDATION_ERROR"
    assert "secretvalue" not in response.text


def test_unhandled_error_hides_details(settings):
    app = create_app(settings)

    @app.get("/boom")
    def boom():
        raise RuntimeError("internal detail")

    with TestClient(app, raise_server_exceptions=False) as client:
        response = client.get("/boom")
    assert response.status_code == 500
    assert response.json()["error"]["code"] == "INTERNAL_ERROR"
    assert "internal detail" not in response.text


def test_test_client_is_served_locally(client):
    response = client.get("/test-client/")
    assert response.status_code == 200
    assert "StallFlow test client" in response.text


def test_test_client_is_not_served_in_production():
    with TestClient(create_app(make_settings(**PRODUCTION))) as client:
        assert client.get("/test-client/").status_code == 404
