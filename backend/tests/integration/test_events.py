from datetime import UTC, datetime, timedelta

import pytest

from tests.conftest import bearer, event_body

EVENTS = "/api/v1/events"


def url(event, tail=""):
    return f"{EVENTS}/{event['id']}{tail}"


def test_create_list_read(api):
    event = api.event(stage="DRAFT")
    assert event["stage"] == "DRAFT" and event["timezone"] == "Asia/Kolkata"
    assert event["planning_revision"] == 1 and event["is_synthetic"] is True
    assert [e["id"] for e in api.http.get(EVENTS, headers=bearer()).json()["items"]] == [
        event["id"]
    ]
    assert api.http.get(url(event), headers=bearer()).json()["name"] == event["name"]


def test_load_in_end_defaults_to_opening(api):
    body = event_body()
    del body["load_in_end_at"]
    event = api.http.post(EVENTS, json=body, headers=bearer()).json()
    assert event["load_in_end_at"] == event["opening_at"]


def later(hours):
    return (datetime.now(UTC) + timedelta(days=30, hours=hours)).isoformat()


@pytest.mark.parametrize(
    "bad",
    [
        {"timezone": "Mars/Base"},
        {"setup_start_at": "2026-12-24T06:30:00"},
        {"setup_start_at": later(5), "load_in_end_at": later(4)},
        {"opening_at": later(9), "end_at": later(8)},
        {"base_fee_paise": -1},
        {"name": "  "},
    ],
)
def test_invalid_events_are_rejected(api, bad):
    response = api.http.post(EVENTS, json=event_body(**bad), headers=bearer())
    assert response.status_code == 422, response.text


def test_two_organisers_cannot_see_each_other(api):
    event = api.event("alice")
    assert api.http.get(url(event), headers=bearer("bob")).status_code == 404
    assert (
        api.http.patch(
            url(event), json={"name": "x", "expected_revision": 1}, headers=bearer("bob")
        ).status_code
        == 404
    )
    assert api.http.get(url(event, "/invitations"), headers=bearer("bob")).status_code == 404
    assert api.http.get(EVENTS, headers=bearer("bob")).json()["items"] == []


def test_update_checks_revision_and_bumps_it_for_plan_changes(api):
    event = api.event(stage="DRAFT")
    renamed = api.http.patch(url(event), json={"name": "New name"}, headers=bearer()).json()
    assert renamed["name"] == "New name" and renamed["planning_revision"] == 1
    change = {"arrival_buffer_min": 10}
    assert api.http.patch(url(event), json=change, headers=bearer()).status_code == 422
    stale = api.http.patch(url(event), json={**change, "expected_revision": 9}, headers=bearer())
    assert stale.status_code == 409 and stale.json()["error"]["code"] == "STALE_REVISION"
    done = api.http.patch(url(event), json={**change, "expected_revision": 1}, headers=bearer())
    assert done.json()["planning_revision"] == 2
    owner = api.http.patch(url(event), json={"owner_id": "x"}, headers=bearer())
    assert owner.status_code == 422


def move(api, event, stage, revision=None):
    return api.http.post(
        url(event, "/transition"),
        json={"target_stage": stage, "expected_revision": revision or event["planning_revision"]},
        headers=bearer(),
    )


def test_stage_transitions(api):
    event = api.event(stage="DRAFT")
    for stage in ("OPEN", "CLOSED", "SETUP_ACTIVE", "DRAFT"):
        assert move(api, event, stage).status_code in (409, 422), stage
    assert move(api, event, "ALLOCATION_FINALIZED").status_code == 422
    assert move(api, event, "ONBOARDING", revision=7).status_code == 409
    assert move(api, event, "ONBOARDING").json()["stage"] == "ONBOARDING"
    repeated = move(api, event, "ONBOARDING")
    assert repeated.status_code == 409
    assert repeated.json()["error"]["details"]["blockers"]


def test_vendor_and_volunteer_reads_are_scoped(api):
    event, other = api.event(), api.event()
    vendor, _, vendor_id = api.sign_in(event["id"], "VENDOR")
    volunteer, _, volunteer_id = api.sign_in(event["id"], "VOLUNTEER")
    second_vendor = api.subject(event["id"], "VENDOR")

    seen = vendor.get(url(event)).json()
    assert seen["name"] == event["name"] and "planning_revision" not in seen
    assert vendor.get(url(other)).status_code == 404
    assert vendor.get(url(event, f"/vendors/{vendor_id}")).status_code == 200
    assert vendor.get(url(event, f"/vendors/{second_vendor}")).status_code == 404
    assert vendor.get(url(event, f"/volunteers/{volunteer_id}")).status_code == 403
    assert vendor.get(url(event, "/invitations")).status_code == 403
    assert vendor.get(EVENTS).status_code == 403
    assert volunteer.get(url(event, f"/volunteers/{volunteer_id}")).status_code == 200
    assert volunteer.get(url(event, f"/vendors/{vendor_id}")).status_code == 403


def test_changes_are_audited_without_secrets(api, db):
    from sqlalchemy import text

    event = api.event()
    token = api.invite(event["id"], "VENDOR", api.subject(event["id"], "VENDOR")).json()["token"]
    with db.connect() as connection:
        rows = connection.execute(text("select action, meta::text from audit_events")).all()
    actions = {row[0] for row in rows}
    assert {"event.created", "event.transitioned", "invitation.created"} <= actions
    assert all(token not in row[1] for row in rows)


def test_models_match_migrations(db):
    from alembic.autogenerate import compare_metadata
    from alembic.runtime.migration import MigrationContext

    from app.models import Base

    with db.connect() as connection:
        context = MigrationContext.configure(connection)
        assert compare_metadata(context, Base.metadata) == []


def test_seed_creates_a_usable_synthetic_event(api):
    from app.cli.seed import seed

    ids = seed(api.app.state.sessions, "alice")
    assert api.invite(ids["event_id"], "VENDOR", ids["vendor_id"]).status_code == 201
