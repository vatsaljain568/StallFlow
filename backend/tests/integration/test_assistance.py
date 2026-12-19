import uuid
from concurrent.futures import ThreadPoolExecutor
from datetime import UTC, datetime, timedelta

import pytest
from sqlalchemy import text
from sqlalchemy.exc import IntegrityError

from tests.conftest import bearer
from tests.integration.helpers import (
    add_vendor,
    add_volunteer,
    current,
    finalize,
    participant,
    preview,
    publish_venue,
    stall,
    url,
)
from tests.integration.test_scheduling import proposal, publish


def iso(moment):
    return moment.isoformat()


def move(api, event, stage):
    return api.http.post(
        url(event, "/transition"),
        json={"target_stage": stage, "expected_revision": current(api, event)["planning_revision"]},
        headers=bearer(),
    )


def opened(api, vendors=1, helpers=3, stage="OPEN"):
    """An event in its OPEN stage. Helper 0 is the zone's primary, helper 1 a general volunteer.

    Helper 0 shares a phone number; helper 1 has one but has not agreed to share it."""
    now = datetime.now(UTC).replace(microsecond=0)
    event = api.event(
        setup_start_at=iso(now - timedelta(minutes=30)),
        load_in_end_at=iso(now + timedelta(hours=3)),
        opening_at=iso(now + timedelta(hours=4)),
        end_at=iso(now + timedelta(hours=12)),
    )
    crew = [
        add_volunteer(
            api,
            event,
            f"Helper {n}",
            contact_phone="+910000000000" if n < 2 else None,
            share_contact=n == 0,
        )
        for n in range(helpers)
    ]
    zone = api.http.post(
        url(event, "/zones"),
        json={
            "name": "North",
            "primary_volunteer_id": crew[0],
            "general_volunteer_ids": crew[1:2],
        },
        headers=bearer(),
    ).json()["id"]
    stalls = [
        {**stall(f"00000000-0000-4000-8000-0000000002{n:02x}", f"S{n}", 2 + 5 * n), "zone_id": zone}
        for n in range(vendors)
    ]
    publish_venue(api, event, stalls)
    ids = [add_vendor(api, event, f"Vendor {n}") for n in range(vendors)]
    assert finalize(api, event, preview(api, event).json()).status_code == 200
    assert publish(api, event, proposal(api, event)).status_code == 200
    assert move(api, event, "SETUP_ACTIVE").status_code == 200
    if stage == "OPEN":
        assert move(api, event, "OPEN").status_code == 200
    return event, ids, crew, zone


def ask(api, event, vendor, helpers_requested=1, **extra):
    client, headers = participant(api, event, "VENDOR", vendor)
    body = {
        "category": "ELECTRICITY",
        "description": "Our power keeps tripping",
        "priority": "NORMAL",
        "helpers_requested": helpers_requested,
        **extra,
    }
    response = client.post(url(event, "/assistance"), json=body, headers=headers)
    return client, headers, response


def organiser(api, event, method, tail, body=None):
    return api.http.request(method, url(event, tail), json=body, headers=bearer())


def assign(api, event, request_id, volunteers):
    return organiser(
        api, event, "POST", f"/assistance/{request_id}/assign", {"volunteer_ids": volunteers}
    )


def detail(api, event, request_id):
    return organiser(api, event, "GET", f"/assistance/{request_id}").json()


def kinds(api, event):
    return [n["kind"] for n in organiser(api, event, "GET", "/notifications").json()["items"]]


def test_opening_records_the_time_and_stops_new_unloading_schedules(api):
    event, _, _, _ = opened(api)
    assert current(api, event)["actual_opened_at"]
    generate = organiser(
        api,
        event,
        "POST",
        "/schedules/generate",
        {"kind": "REPLAN", "expected_revision": current(api, event)["planning_revision"]},
    )
    assert generate.status_code == 409


def test_a_vendor_sees_the_zone_helpers_and_only_agreed_contact_details(api):
    event, (vendor,), crew, zone = opened(api)
    client, _ = participant(api, event, "VENDOR", vendor)
    seen = client.get(url(event, f"/vendors/{vendor}/assigned-volunteer"))
    assert seen.status_code == 200, seen.text
    body = seen.json()
    assert body["zone"]["id"] == zone and body["zone"]["name"] == "North"
    assert body["primary"]["volunteer_id"] == crew[0]
    assert body["primary"]["contact_phone"] == "+910000000000"
    (other,) = body["general"]
    assert other["volunteer_id"] == crew[1] and other["contact_phone"] is None
    assert body["primary"]["available"] is True


def test_the_whole_life_of_a_request(api):
    event, (vendor,), crew, _ = opened(api)
    client, headers, created = ask(api, event, vendor)
    assert created.status_code == 201, created.text
    request = created.json()
    assert request["state"] == "OPEN" and request["vendor_id"] == vendor
    assert request["queue_reason"] == "AWAITING_ASSIGNMENT"
    assert "ASSISTANCE_REQUESTED" in kinds(api, event)

    eligible = organiser(api, event, "GET", f"/assistance/{request['id']}/eligible-volunteers")
    roles = {v["volunteer_id"]: v["zone_role"] for v in eligible.json()["items"]}
    assert roles == {crew[0]: "PRIMARY", crew[1]: "GENERAL", crew[2]: "OTHER"}

    done = assign(api, event, request["id"], [crew[2]])
    assert done.status_code == 200 and done.json()["state"] == "ASSIGNED"
    helper, helper_headers = participant(api, event, "VOLUNTEER", crew[2])
    tasks = helper.get(url(event, f"/volunteers/{crew[2]}/tasks")).json()["items"]
    assert [(t["type"], t["state"], t["assistance_request_id"]) for t in tasks] == [
        ("ASSISTANCE", "RESERVED", request["id"])
    ]
    assert tasks[0]["category"] == "ELECTRICITY" and tasks[0]["priority"] == "NORMAL"

    note = helper.post(
        url(event, f"/assistance/{request['id']}/notes"),
        json={"note": "On my way"},
        headers=helper_headers,
    )
    assert note.status_code == 201
    started = helper.post(
        url(event, f"/assistance/{request['id']}/start"), json={}, headers=helper_headers
    )
    assert started.status_code == 200 and started.json()["state"] == "IN_PROGRESS"
    again = helper.post(
        url(event, f"/assistance/{request['id']}/start"), json={}, headers=helper_headers
    )
    assert again.status_code == 200 and again.json()["state"] == "IN_PROGRESS"
    tasks = helper.get(url(event, f"/volunteers/{crew[2]}/tasks")).json()["items"]
    assert tasks[0]["state"] == "ACTIVE"
    assert [n["note"] for n in detail(api, event, request["id"])["notes"]] == ["On my way"]
    assert "notes" not in client.get(url(event, f"/assistance/{request['id']}")).json()

    resolved = helper.post(
        url(event, f"/assistance/{request['id']}/resolve"),
        json={"resolution_note": "Replaced the fuse"},
        headers=helper_headers,
    )
    assert resolved.status_code == 200 and resolved.json()["state"] == "RESOLVED"
    assert resolved.json()["resolution_note"] == "Replaced the fuse"
    past = helper.get(url(event, f"/volunteers/{crew[2]}/tasks"), params={"state": "PAST"})
    assert [t["state"] for t in past.json()["items"]] == ["RELEASED"]
    mine = client.get(url(event, "/notifications")).json()["items"]
    assert {"ASSISTANCE_ASSIGNED", "ASSISTANCE_STARTED", "ASSISTANCE_RESOLVED"} <= {
        n["kind"] for n in mine
    }
    assert assign(api, event, request["id"], [crew[2]]).status_code == 409  # already resolved


def test_auto_assign_prefers_the_zone_primary_then_general(api):
    event, (vendor,), crew, _ = opened(api)
    _, _, one = ask(api, event, vendor, helpers_requested=2)
    done = organiser(api, event, "POST", f"/assistance/{one.json()['id']}/auto-assign", {})
    assert done.status_code == 200 and done.json()["state"] == "ASSIGNED"
    assert {a["volunteer_id"] for a in done.json()["assignments"]} == {crew[0], crew[1]}
    _, _, two = ask(api, event, vendor, helpers_requested=1)
    left = organiser(api, event, "POST", f"/assistance/{two.json()['id']}/auto-assign", {})
    assert [a["volunteer_id"] for a in left.json()["assignments"]] == [crew[2]]


def test_a_request_waits_in_the_queue_when_there_are_not_enough_helpers(api):
    event, (vendor,), crew, _ = opened(api, helpers=2)
    _, _, created = ask(api, event, vendor, helpers_requested=3)
    request = created.json()
    assert request["state"] == "OPEN" and request["queue_reason"] == "NOT_ENOUGH_HELPERS"
    assert "ASSISTANCE_QUEUED" in kinds(api, event)
    auto = organiser(api, event, "POST", f"/assistance/{request['id']}/auto-assign", {})
    assert auto.status_code == 200 and auto.json()["state"] == "OPEN"
    assert auto.json()["assignments"] == []
    short = assign(api, event, request["id"], crew)
    assert short.status_code == 422  # the full requested count is needed
    assert detail(api, event, request["id"])["state"] == "OPEN"


def test_a_helper_is_never_booked_twice(api):
    event, (vendor,), crew, _ = opened(api)
    first = ask(api, event, vendor)[2].json()["id"]
    second = ask(api, event, vendor)[2].json()["id"]
    assert assign(api, event, first, [crew[0]]).status_code == 200
    clash = assign(api, event, second, [crew[0]])
    assert clash.status_code == 409 and clash.json()["error"]["code"] == "RESOURCE_OCCUPIED"
    assert detail(api, event, second)["state"] == "OPEN"
    eligible = organiser(api, event, "GET", f"/assistance/{second}/eligible-volunteers")
    assert crew[0] not in [v["volunteer_id"] for v in eligible.json()["items"]]


def test_simultaneous_assignments_cannot_double_book_a_helper(api):
    event, (vendor,), crew, _ = opened(api)
    ids = [ask(api, event, vendor)[2].json()["id"] for _ in range(4)]

    def go(request_id):
        return api.participant().post(
            url(event, f"/assistance/{request_id}/assign"),
            json={"volunteer_ids": [crew[0]]},
            headers=bearer(),
        )

    with ThreadPoolExecutor(max_workers=4) as pool:
        codes = sorted(r.status_code for r in pool.map(go, ids))
    assert codes == [200, 409, 409, 409]
    with api.app.state.sessions.begin() as session:
        held = session.execute(
            text("select count(*) from active_helper_assignments where state <> 'RELEASED'")
        ).scalar()
    assert held == 1


def test_priority_and_helper_count_changes_follow_the_rules(api):
    event, (vendor,), crew, _ = opened(api)
    request = ask(api, event, vendor)[2].json()["id"]
    path = f"/assistance/{request}"
    no_reason = organiser(api, event, "PATCH", path, {"priority": "HIGH"})
    assert no_reason.status_code == 422
    high = organiser(api, event, "PATCH", path, {"priority": "HIGH", "reason": "Fire risk"})
    assert high.status_code == 200 and high.json()["priority"] == "HIGH"
    assert assign(api, event, request, [crew[2]]).status_code == 200
    more = organiser(api, event, "PATCH", path, {"helpers_requested": 2, "reason": "Needs two"})
    assert more.status_code == 200
    assert more.json()["state"] == "OPEN" and more.json()["assignments"] == []
    assert more.json()["helpers_requested"] == 2
    free = organiser(api, event, "GET", f"{path}/eligible-volunteers").json()["items"]
    assert crew[2] in [v["volunteer_id"] for v in free]  # released
    assert assign(api, event, request, [crew[1], crew[2]]).status_code == 200
    helper, headers = participant(api, event, "VOLUNTEER", crew[1])
    helper.post(url(event, f"{path}/start"), json={}, headers=headers)
    locked = organiser(api, event, "PATCH", path, {"helpers_requested": 3, "reason": "More"})
    assert locked.status_code == 409
    assert (
        organiser(api, event, "PATCH", path, {"priority": "LOW", "reason": "Calm"}).status_code
        == 200
    )
    helper.post(url(event, f"{path}/resolve"), json={"resolution_note": "Done"}, headers=headers)
    late = organiser(api, event, "PATCH", path, {"priority": "NORMAL", "reason": "Too late"})
    assert late.status_code == 409


def test_requeue_and_cancel_release_helpers_safely(api):
    event, (vendor,), crew, _ = opened(api)
    client, headers, created = ask(api, event, vendor)
    request = created.json()["id"]
    path = f"/assistance/{request}"
    assert assign(api, event, request, [crew[2]]).status_code == 200
    back = organiser(api, event, "POST", f"{path}/requeue", {"reason": "Wrong skills"})
    assert back.status_code == 200 and back.json()["state"] == "OPEN"
    assert back.json()["assignments"] == []
    note = [n for n in organiser(api, event, "GET", "/notifications").json()["items"]]
    assert assign(api, event, request, [crew[2]]).status_code == 200
    helper, helper_headers = participant(api, event, "VOLUNTEER", crew[2])
    helper.post(url(event, f"{path}/start"), json={}, headers=helper_headers)
    unsure = organiser(api, event, "POST", f"{path}/requeue", {"reason": "Switch"})
    assert unsure.status_code == 409 and unsure.json()["error"]["code"] == "CONFIRMATION_REQUIRED"
    refused = client.post(
        url(event, f"{path}/cancel"), json={"reason": "Fixed it"}, headers=headers
    )
    assert refused.status_code == 409  # the vendor cannot cancel once work has started
    stop = organiser(api, event, "POST", f"{path}/cancel", {"reason": "Moved on"})
    assert stop.status_code == 409
    done = organiser(
        api, event, "POST", f"{path}/cancel", {"reason": "Moved on", "confirmed_released": True}
    )
    assert done.status_code == 200 and done.json()["state"] == "CANCELLED"
    again = organiser(
        api, event, "POST", f"{path}/cancel", {"reason": "Moved on", "confirmed_released": True}
    )
    assert again.status_code == 200 and again.json()["state"] == "CANCELLED"
    free = organiser(
        api,
        event,
        "POST",
        "/assistance",
        {
            "vendor_id": vendor,
            "category": "GENERAL",
            "description": "x",
            "priority": "LOW",
            "helpers_requested": 3,
        },
    ).json()["id"]
    assert assign(api, event, free, crew).status_code == 200  # everyone was released
    assert note is not None
    own, own_headers, mine = ask(api, event, vendor)
    cancel = own.post(
        url(event, f"/assistance/{mine.json()['id']}/cancel"),
        json={"reason": "No longer needed"},
        headers=own_headers,
    )
    assert cancel.status_code == 200 and cancel.json()["state"] == "CANCELLED"


def test_people_only_see_what_is_theirs(api):
    event, (first, second), crew, _ = opened(api, vendors=2)
    mine = ask(api, event, first)[2].json()["id"]
    other_client, other_headers, _ = ask(api, event, second)
    assert other_client.get(url(event, f"/assistance/{mine}")).status_code == 404
    listed = other_client.get(url(event, "/assistance")).json()["items"]
    assert [r["vendor_id"] for r in listed] == [second]
    stranger, stranger_headers = participant(api, event, "VOLUNTEER", crew[2])
    assert stranger.get(url(event, f"/assistance/{mine}")).status_code == 404
    assert stranger.get(url(event, "/assistance")).json()["items"] == []
    assert assign(api, event, mine, [crew[2]]).status_code == 200
    assert stranger.get(url(event, f"/assistance/{mine}")).status_code == 200
    assert [r["id"] for r in stranger.get(url(event, "/assistance")).json()["items"]] == [mine]
    for tail, body in (
        (f"/assistance/{mine}/assign", {"volunteer_ids": [crew[2]]}),
        (f"/assistance/{mine}/auto-assign", {}),
        (f"/assistance/{mine}/requeue", {"reason": "x"}),
        (f"/assistance/{mine}/cancel", {"reason": "x"}),
    ):
        assert (
            stranger.post(url(event, tail), json=body, headers=stranger_headers).status_code == 403
        )
    patch = stranger.patch(
        url(event, f"/assistance/{mine}"),
        json={"priority": "LOW", "reason": "x"},
        headers=stranger_headers,
    )
    assert patch.status_code == 403
    vendor_client, vendor_headers = participant(api, event, "VENDOR", first)
    note = vendor_client.post(
        url(event, f"/assistance/{mine}/notes"), json={"note": "hi"}, headers=vendor_headers
    )
    assert note.status_code == 403
    outsider, outsider_headers = participant(api, event, "VOLUNTEER", crew[1])
    refused = outsider.post(
        url(event, f"/assistance/{mine}/notes"), json={"note": "hi"}, headers=outsider_headers
    )
    assert refused.status_code == 404


def test_vendor_feedback_is_kept_apart_from_the_request(api):
    event, (vendor,), crew, _ = opened(api)
    client, headers, created = ask(api, event, vendor)
    request = created.json()["id"]
    path = f"/assistance/{request}/feedback"
    early = client.post(url(event, path), json={"description": "All fixed"}, headers=headers)
    assert early.status_code == 409  # nothing has been worked on yet
    assign(api, event, request, [crew[2]])
    sent = client.post(url(event, path), json={"description": "All fixed"}, headers=headers)
    assert sent.status_code == 201, sent.text
    assert detail(api, event, request)["state"] == "ASSIGNED"
    reports = organiser(api, event, "GET", "/vendor-reports").json()["items"]
    assert [(r["kind"], r["assistance_request_id"]) for r in reports] == [
        ("ASSISTANCE_FEEDBACK", request)
    ]
    assert organiser(api, event, "GET", "/operations").json()["setup_issue_report_count"] == 0


def test_the_organiser_is_alerted_when_helpers_fail_or_come_free(api):
    event, (vendor,), crew, _ = opened(api, helpers=1)
    first = ask(api, event, vendor)[2].json()["id"]
    waiting = ask(api, event, vendor)[2].json()["id"]
    assert assign(api, event, first, [crew[0]]).status_code == 200
    away = organiser(
        api, event, "POST", f"/volunteers/{crew[0]}/availability", {"available": False}
    )
    assert away.status_code == 200
    assert "ASSIGNED_HELPER_UNAVAILABLE" in kinds(api, event)
    assert detail(api, event, first)["state"] == "ASSIGNED"  # the organiser decides what next
    assert (
        organiser(
            api, event, "POST", f"/assistance/{first}/requeue", {"reason": "Helper away"}
        ).status_code
        == 200
    )
    back = organiser(api, event, "POST", f"/volunteers/{crew[0]}/availability", {"available": True})
    assert back.status_code == 200 and "HELPER_FREED" in kinds(api, event)
    assert detail(api, event, waiting)["state"] == "OPEN"


def test_closing_waits_for_work_in_progress_and_cancels_the_rest(api):
    event, (vendor,), crew, _ = opened(api)
    vendor_client, vendor_headers = participant(api, event, "VENDOR", vendor)
    working = ask(api, event, vendor)[2].json()["id"]
    reserved = ask(api, event, vendor)[2].json()["id"]
    queued = ask(api, event, vendor)[2].json()["id"]
    assign(api, event, working, [crew[0]])
    assign(api, event, reserved, [crew[1]])
    helper, headers = participant(api, event, "VOLUNTEER", crew[0])
    helper.post(url(event, f"/assistance/{working}/start"), json={}, headers=headers)
    blocked = move(api, event, "CLOSED")
    assert blocked.status_code == 409 and blocked.json()["error"]["details"]["blockers"]
    helper.post(
        url(event, f"/assistance/{working}/resolve"),
        json={"resolution_note": "Done"},
        headers=headers,
    )
    assert move(api, event, "CLOSED").status_code == 200
    assert detail(api, event, working)["state"] == "RESOLVED"
    for ident in (reserved, queued):
        assert detail(api, event, ident)["state"] == "CANCELLED"
    with api.app.state.sessions.begin() as session:
        left = session.execute(
            text("select count(*) from active_helper_assignments where state <> 'RELEASED'")
        ).scalar()
        reason = session.execute(
            text("select count(*) from audit_events where action = 'assistance.cancelled_on_close'")
        ).scalar()
    assert left == 0 and reason == 2
    late = vendor_client.post(
        url(event, "/assistance"),
        json={
            "category": "GENERAL",
            "description": "Too late",
            "priority": "LOW",
            "helpers_requested": 1,
        },
        headers=vendor_headers,
    )
    assert late.status_code == 401  # closing the event ends every participant session


def test_requests_are_only_possible_while_the_event_is_open(api):
    event, (vendor,), _, _ = opened(api, stage="SETUP_ACTIVE")
    assert ask(api, event, vendor)[2].status_code == 409


def test_requests_are_checked_and_an_organiser_can_ask_for_a_vendor(api):
    event, (first, second), _, _ = opened(api, vendors=2)
    client, headers, _ = ask(api, event, first, category="CATERING")
    bad = client.post(
        url(event, "/assistance"),
        json={
            "category": "CATERING",
            "description": "x",
            "priority": "LOW",
            "helpers_requested": 1,
        },
        headers=headers,
    )
    assert bad.status_code == 422
    zero = client.post(
        url(event, "/assistance"),
        json={"category": "GENERAL", "description": "x", "priority": "LOW", "helpers_requested": 0},
        headers=headers,
    )
    assert zero.status_code == 422
    others = client.post(
        url(event, "/assistance"),
        json={
            "vendor_id": second,
            "category": "GENERAL",
            "description": "x",
            "priority": "LOW",
            "helpers_requested": 1,
        },
        headers=headers,
    )
    assert others.status_code in (403, 404)
    mine = organiser(
        api,
        event,
        "POST",
        "/assistance",
        {
            "vendor_id": second,
            "category": "WATER",
            "description": "Leak",
            "priority": "HIGH",
            "helpers_requested": 1,
        },
    )
    assert mine.status_code == 201 and mine.json()["vendor_id"] == second
    no_vendor = organiser(
        api,
        event,
        "POST",
        "/assistance",
        {"category": "WATER", "description": "Leak", "priority": "HIGH", "helpers_requested": 1},
    )
    assert no_vendor.status_code == 422
    listed = organiser(api, event, "GET", "/assistance", None).json()["items"]
    assert len(listed) == 1
    filtered = api.http.get(
        url(event, "/assistance"), params={"status": "ASSIGNED"}, headers=bearer()
    )
    assert filtered.json()["items"] == []


def test_the_database_allows_only_one_kind_of_hold_per_helper(api):
    event, (vendor,), crew, _ = opened(api)
    request = ask(api, event, vendor)[2].json()["id"]
    assert assign(api, event, request, [crew[0]]).status_code == 200
    with pytest.raises(IntegrityError), api.app.state.sessions.begin() as session:
        session.execute(
            text(
                "insert into active_helper_assignments (id, event_id, volunteer_id, state) "
                "select gen_random_uuid(), event_id, volunteer_id, 'RESERVED' "
                "from active_helper_assignments limit 1"
            )
        )
    with pytest.raises(IntegrityError), api.app.state.sessions.begin() as session:
        session.execute(
            text(
                "insert into active_helper_assignments "
                "(id, event_id, volunteer_id, assistance_request_id, state) "
                "select gen_random_uuid(), event_id, volunteer_id, assistance_request_id, "
                "'RESERVED' from active_helper_assignments limit 1"
            )
        )
    assert uuid.UUID(request)


def test_a_volunteer_can_say_they_cannot_complete_a_task(api):
    event, (vendor,), crew, _ = opened(api, helpers=2)
    first = ask(api, event, vendor)[2].json()["id"]
    assert assign(api, event, first, [crew[0]]).status_code == 200
    holder, holder_headers = participant(api, event, "VOLUNTEER", crew[0])
    other, other_headers = participant(api, event, "VOLUNTEER", crew[1])
    path = url(event, f"/assistance/{first}/unable")
    body = {"reason": "The fuse box is locked"}

    assert other.post(path, json=body, headers=other_headers).status_code == 404
    reported = holder.post(path, json=body, headers=holder_headers)

    assert reported.status_code == 200, reported.text
    assert reported.json()["state"] == "ASSIGNED"  # the organiser decides what next
    assert "The fuse box is locked" in reported.json()["notes"][-1]["note"]
    assert "HELPER_UNABLE" in kinds(api, event)
