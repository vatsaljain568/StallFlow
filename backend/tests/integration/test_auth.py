import threading
from datetime import UTC, datetime, timedelta

import pytest
from cryptography.hazmat.primitives.asymmetric import rsa
from sqlalchemy import text

from tests.conftest import ORIGIN, bearer, organiser_token

ME = "/api/v1/me"
EXCHANGE = "/api/v1/auth/invitations/exchange"


def auth(token):
    return {"Authorization": f"Bearer {token}"}


def test_organiser_is_created_on_first_use_and_can_set_a_name(api):
    first = api.http.get(ME, headers=bearer()).json()
    assert first["actor_type"] == "ORGANISER" and first["name"] is None
    api.http.patch(ME, json={"display_name": "Alice"}, headers=bearer())
    again = api.http.get(ME, headers=bearer()).json()
    assert again["name"] == "Alice" and again["actor_id"] == first["actor_id"]


@pytest.mark.parametrize(
    "token",
    [
        organiser_token(iss="someone-else"),
        organiser_token(client_id="other-client"),
        organiser_token(token_use="id"),
        organiser_token(exp=datetime.now(UTC) - timedelta(minutes=1)),
        organiser_token(key=rsa.generate_private_key(public_exponent=65537, key_size=2048)),
        "not-a-token",
    ],
)
def test_bad_organiser_tokens_are_rejected(api, token):
    response = api.http.get(ME, headers=auth(token))
    assert response.status_code == 401
    assert response.json()["error"]["code"] == "UNAUTHENTICATED"


def test_no_credentials_is_401(api):
    assert api.http.get(ME).status_code == 401


def test_invitation_gives_a_scoped_session_once(api):
    event = api.event()
    client, headers, vendor_id = api.sign_in(event["id"], "VENDOR")
    me = client.get(ME).json()
    assert (me["actor_type"], me["actor_id"], me["event_id"]) == ("VENDOR", vendor_id, event["id"])
    assert client.get("/api/v1/auth/session").json()["csrf_token"] == headers["X-CSRF-Token"]


def test_exchange_sets_a_protected_cookie_and_stores_only_hashes(api, db):
    event = api.event()
    token = api.invite(event["id"], "VENDOR", api.subject(event["id"], "VENDOR")).json()["token"]
    response = api.participant().post(EXCHANGE, json={"token": token}, headers={"Origin": ORIGIN})
    cookie = response.headers["set-cookie"].lower()
    assert "httponly" in cookie and "samesite=lax" in cookie
    secret = response.cookies["stallflow_session"]
    with db.connect() as connection:
        stored = connection.scalar(text("select token_hash from invitations"))
        session_hash = connection.scalar(text("select session_hash from participant_sessions"))
    assert token != stored and secret != session_hash
    listing = api.http.get(f"/api/v1/events/{event['id']}/invitations", headers=bearer()).text
    assert token not in listing and stored not in listing


def exchange_code(api, token, origin=ORIGIN):
    response = api.participant().post(EXCHANGE, json={"token": token}, headers={"Origin": origin})
    return response.status_code, response.json().get("error", {}).get("code")


def test_used_revoked_expired_and_unknown_invitations(api, db):
    event = api.event()
    vendor = api.subject(event["id"], "VENDOR")
    used = api.invite(event["id"], "VENDOR", vendor).json()["token"]
    assert exchange_code(api, used) == (200, None)
    assert exchange_code(api, used) == (401, "INVITATION_USED")

    revoked = api.invite(event["id"], "VENDOR", vendor).json()
    url = f"/api/v1/events/{event['id']}/invitations/{revoked['id']}/revoke"
    assert api.http.post(url, json={}, headers=bearer()).status_code == 200
    assert exchange_code(api, revoked["token"]) == (401, "INVITATION_REVOKED")

    expired = api.invite(event["id"], "VENDOR", vendor).json()["token"]
    with db.begin() as connection:
        connection.execute(
            text(
                "update invitations set expires_at = now() - interval '1 minute' "
                "where redeemed_at is null and revoked_at is null"
            )
        )
    assert exchange_code(api, expired) == (401, "INVITATION_EXPIRED")
    assert exchange_code(api, "unknown-token") == (401, "INVITATION_INVALID")


def test_exchange_needs_an_approved_origin(api):
    event = api.event()
    token = api.invite(event["id"], "VENDOR", api.subject(event["id"], "VENDOR")).json()["token"]
    assert exchange_code(api, token, "https://evil.example") == (403, "FORBIDDEN")


def test_concurrent_exchange_redeems_once(api):
    event = api.event()
    token = api.invite(event["id"], "VENDOR", api.subject(event["id"], "VENDOR")).json()["token"]
    results = []
    threads = [
        threading.Thread(target=lambda: results.append(exchange_code(api, token)[0]))
        for _ in range(6)
    ]
    for thread in threads:
        thread.start()
    for thread in threads:
        thread.join()
    assert sorted(results) == [200, 401, 401, 401, 401, 401]


def test_reissue_revokes_the_previous_session(api):
    event = api.event()
    client, _, vendor = api.sign_in(event["id"], "VENDOR")
    api.invite(event["id"], "VENDOR", vendor)
    response = client.get(ME)
    assert response.status_code == 401
    assert response.json()["error"]["code"] == "SESSION_EXPIRED"


def test_cookie_mutations_need_csrf_and_origin_and_logout_revokes(api):
    event = api.event()
    client, headers, _ = api.sign_in(event["id"], "VOLUNTEER")
    logout = "/api/v1/auth/logout"
    assert client.post(logout, headers={"Origin": ORIGIN}).status_code == 403
    assert client.post(logout, headers={**headers, "X-CSRF-Token": "wrong"}).status_code == 403
    bad_origin = {**headers, "Origin": "https://evil.example"}
    assert client.post(logout, headers=bad_origin).status_code == 403
    cookie = client.cookies["stallflow_session"]
    assert client.post(logout, headers=headers).status_code == 204
    client.cookies.set("stallflow_session", cookie)
    assert client.get(ME).status_code == 401


def test_invitations_follow_event_stage_and_ownership(api):
    draft = api.event(stage="DRAFT")
    vendor = api.subject(draft["id"], "VENDOR")
    assert api.invite(draft["id"], "VENDOR", vendor).status_code == 409
    event = api.event()
    assert api.invite(event["id"], "VENDOR", vendor).status_code == 404  # other event's vendor
    assert api.invite(event["id"], "VENDOR", vendor, user="bob").status_code == 404


def test_exchange_is_rate_limited(api):
    codes = {exchange_code(api, "guess")[0] for _ in range(40)}
    assert 429 in codes


def test_dev_tokens_are_useless_in_production(db):
    from fastapi.testclient import TestClient

    from app.main import create_app
    from tests.conftest import KEY, make_settings
    from tests.unit.test_config import PRODUCTION

    app = create_app(make_settings(**PRODUCTION))
    assert app.state.verifier.issuer.startswith("https://cognito-idp.")
    app.state.verifier.key_for = lambda _: KEY.public_key()  # no network in tests
    with TestClient(app) as client:
        assert client.get(ME, headers=bearer()).status_code == 401


def test_cognito_verifier_accepts_only_its_own_tokens():
    from app.modules.auth.tokens import TokenVerifier
    from tests.conftest import KEY

    issuer = "https://cognito-idp.ap-south-1.amazonaws.com/pool"
    verify = TokenVerifier(issuer, "client", lambda _: KEY.public_key()).subject
    assert verify(organiser_token("u1", iss=issuer, client_id="client")) == "u1"
    with pytest.raises(Exception):  # noqa: B017
        verify(organiser_token("u1"))
