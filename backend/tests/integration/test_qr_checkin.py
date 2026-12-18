from sqlalchemy import text

from tests.conftest import bearer
from tests.integration.helpers import (
    add_vendor,
    add_volunteer,
    current,
    finalize,
    participant,
    preview,
    publish_venue,
    url,
)
from tests.integration.test_scheduling import allocated_event


def issue(api, event, vendor, headers=None, client=None):
    client = client or api.http
    return client.post(
        url(event, f"/vendors/{vendor}/check-in-code"), json={}, headers=headers or bearer()
    )


def scan(api, event, code, headers=None, client=None):
    client = client or api.http
    return client.post(
        url(event, "/check-in/scan"), json={"code": code}, headers=headers or bearer()
    )


def vendor_row(api, event, vendor):
    return api.http.get(url(event, f"/vendors/{vendor}"), headers=bearer()).json()


def test_a_vendor_shows_a_code_and_the_organiser_scans_it(api):
    event, vendor, _ = allocated_event(api)
    client, headers = participant(api, event, "VENDOR", vendor)
    made = issue(api, event, vendor, headers, client)
    assert made.status_code == 200, made.text
    body = made.json()
    assert body["code"].startswith("SFCI.") and body["qr_svg"].lstrip().startswith("<svg")
    assert body["expires_at"] and body["vendor_id"] == vendor
    before = current(api, event)["planning_revision"]
    done = scan(api, event, body["code"])
    assert done.status_code == 200, done.text
    assert done.json()["vendor"]["status"] == "WAITING"
    assert vendor_row(api, event, vendor)["checked_in_at"] is not None
    assert current(api, event)["planning_revision"] >= before
    again = scan(api, event, body["code"])
    assert again.status_code == 409 and again.json()["error"]["code"] == "CODE_USED"


def test_a_new_code_replaces_the_old_one(api):
    event, vendor, _ = allocated_event(api)
    first = issue(api, event, vendor).json()["code"]
    second = issue(api, event, vendor).json()["code"]
    assert first != second
    old = scan(api, event, first)
    assert old.status_code == 409 and old.json()["error"]["code"] == "CODE_REPLACED"
    assert scan(api, event, second).status_code == 200


def test_unknown_foreign_and_expired_codes_are_refused(api):
    event, vendor, _ = allocated_event(api)
    other, other_vendor, _ = allocated_event(api)
    code = issue(api, event, vendor).json()["code"]
    for bad in ("SFCI.nonsense", "garbage", "SFCI." + "a" * 43, ""):
        reply = scan(api, event, bad)
        assert reply.status_code in (404, 422), (bad, reply.text)
    foreign = scan(api, other, code)  # a code from another event
    assert foreign.status_code == 404 and foreign.json()["error"]["code"] == "INVALID_CODE"
    assert scan(api, event, code, headers=bearer("bob")).status_code == 404
    with api.app.state.sessions.begin() as session:
        session.execute(text("update check_in_codes set expires_at = now() - interval '1 minute'"))
    late = scan(api, event, code)
    assert late.status_code == 409 and late.json()["error"]["code"] == "CODE_EXPIRED"
    assert vendor_row(api, event, vendor)["status"] == "ALLOCATED"
    assert other_vendor


def test_only_the_right_people_can_issue_and_scan(api):
    event = api.event()
    publish_venue(api, event)
    vendor, rival = add_vendor(api, event), add_vendor(api, event, "Rival")
    helper = add_volunteer(api, event)
    assert finalize(api, event, preview(api, event).json()).status_code == 200
    mine, mine_headers = participant(api, event, "VENDOR", vendor)
    other = issue(api, event, rival, mine_headers, mine)
    assert other.status_code == 404  # a vendor cannot ask for another vendor's code
    code = issue(api, event, vendor, mine_headers, mine).json()["code"]
    assert scan(api, event, code, mine_headers, mine).status_code == 403
    crew, crew_headers = participant(api, event, "VOLUNTEER", helper)
    assert scan(api, event, code, crew_headers, crew).status_code == 403
    assert issue(api, event, vendor, crew_headers, crew).status_code == 403
    assert api.http.post(url(event, "/check-in/scan"), json={"code": code}).status_code == 401
    assert issue(api, event, vendor).status_code == 200  # the organiser may issue one too


def test_codes_follow_the_check_in_rules(api):
    early = api.event()
    waiting = add_vendor(api, early)
    reply = issue(api, early, waiting)
    assert reply.status_code == 409 and reply.json()["error"]["code"] == "INVALID_TRANSITION"
    event, vendor, _ = allocated_event(api)
    code = issue(api, event, vendor).json()["code"]
    api.http.post(url(event, f"/vendors/{vendor}/cancel"), json={"reason": "Ill"}, headers=bearer())
    refused = scan(api, event, code)
    assert refused.status_code == 409
    assert vendor_row(api, event, vendor)["checked_in_at"] is None
    event, vendor, _ = allocated_event(api)
    api.http.post(url(event, f"/vendors/{vendor}/check-in"), json={}, headers=bearer())
    second = issue(api, event, vendor)
    assert second.status_code == 409 and second.json()["error"]["code"] == "ALREADY_CHECKED_IN"


def test_the_code_is_stored_only_as_a_hash_and_never_logged(api):
    event, vendor, _ = allocated_event(api)
    code = issue(api, event, vendor).json()["code"]
    scan(api, event, code)
    secret = code.removeprefix("SFCI.")
    with api.app.state.sessions.begin() as session:
        stored = session.execute(text("select token_hash from check_in_codes")).scalars().all()
        audit = session.execute(text("select action, meta::text from audit_events")).all()
    assert stored and all(secret not in value and code not in value for value in stored)
    assert not any(secret in meta for _, meta in audit)
    assert any(action == "vendor.check_in_code_issued" for action, _ in audit)
    assert any(action == "vendor.checked_in" for action, _ in audit)
