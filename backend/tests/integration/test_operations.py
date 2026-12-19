import uuid
from datetime import UTC, datetime, timedelta

import pytest
from sqlalchemy import text
from sqlalchemy.exc import IntegrityError

from tests.conftest import bearer
from tests.integration.helpers import (
    BAY,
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
from tests.integration.test_scheduling import proposal, publish, run_worker


def iso(moment):
    return moment.isoformat()


def live(api, vendors=1, helpers=1, helpers_required=0, **extra):
    """A published schedule with the event already in setup, started 30 minutes ago."""
    now = datetime.now(UTC).replace(microsecond=0)
    event = api.event(
        setup_start_at=iso(now - timedelta(minutes=30)),
        load_in_end_at=iso(now + timedelta(hours=3)),
        opening_at=iso(now + timedelta(hours=4)),
        end_at=iso(now + timedelta(hours=12)),
    )
    # One plain stall per vendor, so vendors can be added freely and utility changes are refused.
    publish_venue(
        api,
        event,
        [
            stall(f"00000000-0000-4000-8000-0000000001{n:02x}", f"S{n}", 2 + 5 * n)
            for n in range(max(vendors, 1))
        ],
    )
    ids = [
        add_vendor(api, event, f"Vendor {n}", helpers_required=helpers_required, **extra)
        for n in range(vendors)
    ]
    crew = [add_volunteer(api, event, f"Helper {n}") for n in range(helpers)]
    assert finalize(api, event, preview(api, event).json()).status_code == 200
    plan = proposal(api, event)
    assert publish(api, event, plan).status_code == 200
    moved = api.http.post(
        url(event, "/transition"),
        json={
            "target_stage": "SETUP_ACTIVE",
            "expected_revision": current(api, event)["planning_revision"],
        },
        headers=bearer(),
    )
    assert moved.status_code == 200, moved.text
    # Earliest planned slot first, so tests can call vendors in plan order.
    starts = {a["vendor_id"]: a["unload_start_at"] for a in published(api, event)["assignments"]}
    return event, sorted(ids, key=lambda v: starts[v]), crew, plan


def post(api, event, tail, body=None, user="alice"):
    return api.http.post(url(event, tail), json=body or {}, headers=bearer(user))


def get(api, event, tail):
    return api.http.get(url(event, tail), headers=bearer())


def revision(api, event):
    return current(api, event)["planning_revision"]


def published(api, event):
    return get(api, event, "/schedules/published").json()["schedule"]


def slot(api, event, vendor):
    return next(a for a in published(api, event)["assignments"] if a["vendor_id"] == vendor)


def call(api, event, vendor, plan_id=None):
    plan_id = plan_id or published(api, event)["id"]
    return post(api, event, f"/vendors/{vendor}/call", {"schedule_id": plan_id})


def run_job(api, event, job_id):
    run_worker(api)
    job = get(api, event, f"/schedule-jobs/{job_id}").json()
    assert job["status"] == "DONE", job
    return get(api, event, f"/schedules/{job['proposal_id']}").json()


def disrupt(api, event, kind, target, details=None, revision_=None):
    return post(
        api,
        event,
        "/disruptions",
        {
            "type": kind,
            "target_id": target,
            "details": details or {},
            "expected_revision": revision_ if revision_ is not None else revision(api, event),
        },
    )


def test_a_vendor_goes_from_arrival_to_ready(api):
    event, (vendor,), (helper,), _ = live(api, helpers_required=1)
    client, headers = participant(api, event, "VENDOR", vendor)
    helper_client, _ = participant(api, event, "VOLUNTEER", helper)
    status = lambda: current_vendor(api, event, vendor)  # noqa: E731

    assert call(api, event, vendor).status_code == 409  # not checked in yet
    arrived = client.post(url(event, f"/vendors/{vendor}/check-in"), json={}, headers=headers)
    assert arrived.status_code == 200 and arrived.json()["status"] == "WAITING"
    assert status()["checked_in_at"]

    called = call(api, event, vendor)
    assert called.status_code == 200, called.text
    operation = called.json()
    assert operation["bay_id"] == BAY and operation["volunteer_ids"] == [helper]
    assert status()["status"] == "CALLED"
    tasks = helper_client.get(url(event, f"/volunteers/{helper}/tasks")).json()["items"]
    assert [(t["state"], t["operation_id"]) for t in tasks] == [
        ("RESERVED", operation["operation_id"])
    ]

    body = {"operation_id": operation["operation_id"]}
    assert post(api, event, f"/vendors/{vendor}/unloading/start", body).status_code == 200
    assert status()["status"] == "UNLOADING"
    tasks = helper_client.get(url(event, f"/volunteers/{helper}/tasks")).json()["items"]
    assert tasks[0]["state"] == "ACTIVE"
    assert post(api, event, f"/vendors/{vendor}/ready").status_code == 409  # still unloading

    assert post(api, event, f"/vendors/{vendor}/unloading/finish", body).status_code == 200
    assert status()["status"] == "SETTING_UP"
    tasks = helper_client.get(url(event, f"/volunteers/{helper}/tasks")).json()["items"]
    assert tasks[0]["state"] == "RELEASED"
    ready = client.post(url(event, f"/vendors/{vendor}/ready"), json={}, headers=headers)
    assert ready.status_code == 200 and ready.json()["status"] == "READY"
    assert status()["ready_at"]
    past = helper_client.get(url(event, f"/volunteers/{helper}/tasks"), params={"state": "PAST"})
    assert [t["state"] for t in past.json()["items"]] == ["RELEASED"]


def current_vendor(api, event, vendor):
    return get(api, event, f"/vendors/{vendor}").json()


def test_on_plan_actions_queue_no_replan_and_leave_others_usable(api):
    event, (first, second), _, _ = live(api, vendors=2)
    before = revision(api, event)
    jobs = len(get(api, event, "/schedule-jobs").json()["items"])
    for vendor in (first, second):
        client, headers = participant(api, event, "VENDOR", vendor)
        assert (
            client.post(
                url(event, f"/vendors/{vendor}/check-in"), json={}, headers=headers
            ).status_code
            == 200
        )
    operation = call(api, event, first).json()
    body = {"operation_id": operation["operation_id"]}
    assert post(api, event, f"/vendors/{first}/unloading/start", body).status_code == 200
    assert post(api, event, f"/vendors/{first}/unloading/finish", body).status_code == 200
    assert revision(api, event) == before
    assert len(get(api, event, "/schedule-jobs").json()["items"]) == jobs
    assert slot(api, event, second)["validity"] == "VALID"
    assert call(api, event, second).status_code == 200


def test_an_occupied_bay_cannot_be_given_to_a_second_vendor(api):
    event, (first, second), _, _ = live(api, vendors=2)
    for vendor in (first, second):
        client, headers = participant(api, event, "VENDOR", vendor)
        client.post(url(event, f"/vendors/{vendor}/check-in"), json={}, headers=headers)
    assert call(api, event, first).status_code == 200
    refused = call(api, event, second)
    assert refused.status_code == 409 and refused.json()["error"]["code"] in (
        "RESOURCE_OCCUPIED",
        "RESOURCE_RESERVED",
    )
    assert current_vendor(api, event, second)["status"] == "WAITING"


def test_calling_a_vendor_tells_them_which_bay(api):
    event, (vendor,), _, _ = live(api)
    client, headers = participant(api, event, "VENDOR", vendor)
    client.post(url(event, f"/vendors/{vendor}/check-in"), json={}, headers=headers)
    assert call(api, event, vendor).status_code == 200
    assert call(api, event, vendor).status_code == 200  # a repeat tells them nothing twice
    notes = client.get(url(event, "/notifications")).json()["items"]
    (called,) = [n for n in notes if n["kind"] == "CALLED"]
    assert called["payload"]["message"] == "You are called. Drive to bay B1 now."


def test_a_stale_or_wrong_plan_cannot_authorise_a_call(api):
    event, (vendor,), _, _ = live(api)
    client, headers = participant(api, event, "VENDOR", vendor)
    client.post(url(event, f"/vendors/{vendor}/check-in"), json={}, headers=headers)
    wrong = call(api, event, vendor, plan_id=str(uuid.uuid4()))
    assert wrong.status_code == 409 and wrong.json()["error"]["code"] == "STALE_ASSIGNMENT"
    # The vendor cannot authorise their own call.
    own = client.post(
        url(event, f"/vendors/{vendor}/call"),
        json={"schedule_id": published(api, event)["id"]},
        headers=headers,
    )
    assert own.status_code == 403


def test_repeating_a_mutation_is_safe(api):
    event, (vendor,), _, _ = live(api)
    client, headers = participant(api, event, "VENDOR", vendor)
    check_in = url(event, f"/vendors/{vendor}/check-in")
    first = client.post(check_in, json={}, headers=headers)
    again = client.post(check_in, json={}, headers=headers)
    assert first.status_code == again.status_code == 200
    assert first.json()["checked_in_at"] == again.json()["checked_in_at"]
    one, two = call(api, event, vendor).json(), call(api, event, vendor).json()
    assert one == two
    body = {"operation_id": one["operation_id"]}
    start = [post(api, event, f"/vendors/{vendor}/unloading/start", body) for _ in range(2)]
    assert [r.status_code for r in start] == [200, 200] and start[0].json() == start[1].json()
    end = [post(api, event, f"/vendors/{vendor}/unloading/finish", body) for _ in range(2)]
    assert [r.status_code for r in end] == [200, 200] and end[0].json() == end[1].json()


def test_retracting_a_call_frees_the_bay_and_helpers(api):
    event, (first, second), (helper,), _ = live(api, vendors=2, helpers_required=1)
    for vendor in (first, second):
        client, headers = participant(api, event, "VENDOR", vendor)
        client.post(url(event, f"/vendors/{vendor}/check-in"), json={}, headers=headers)
    assert call(api, event, first).status_code == 200
    gone = post(api, event, f"/vendors/{first}/retract-call", {"reason": "Wrong vehicle"})
    assert gone.status_code == 200 and gone.json()["status"] == "WAITING"
    early = call(api, event, second)  # first's slot is still reserved ahead of it
    assert early.status_code == 409 and early.json()["error"]["code"] == "RESOURCE_RESERVED"
    assert call(api, event, first).status_code == 200
    ops = get(api, event, "/operations").json()
    assert all(o["state"] in ("CALLED", "IN_PROGRESS") for o in ops["active_operations"])
    assert len(ops["active_operations"]) == 1


def test_recorded_times_can_be_corrected_with_an_audit_trail(api):
    event, (vendor,), _, _ = live(api)
    client, headers = participant(api, event, "VENDOR", vendor)
    client.post(url(event, f"/vendors/{vendor}/check-in"), json={}, headers=headers)
    op = call(api, event, vendor).json()
    body = {"operation_id": op["operation_id"]}
    post(api, event, f"/vendors/{vendor}/unloading/start", body)
    path = f"/vendors/{vendor}/corrections"
    assert (
        post(api, event, path, {"unload_end_at": iso(datetime.now(UTC)), "reason": "x"}).status_code
        == 409
    )
    post(api, event, f"/vendors/{vendor}/unloading/finish", body)
    now = datetime.now(UTC)
    future = post(api, event, path, {"unload_end_at": iso(now + timedelta(hours=1)), "reason": "x"})
    assert future.status_code == 422
    reversed_ = post(
        api,
        event,
        path,
        {
            "unload_start_at": iso(now),
            "unload_end_at": iso(now - timedelta(minutes=5)),
            "reason": "x",
        },
    )
    assert reversed_.status_code == 422
    unrecorded = post(api, event, path, {"ready_at": iso(now), "reason": "Not ready yet"})
    assert unrecorded.status_code == 409
    fixed = post(
        api, event, path, {"checked_in_at": iso(now - timedelta(minutes=25)), "reason": "Typo"}
    )
    assert fixed.status_code == 200, fixed.text
    assert current_vendor(api, event, vendor)["status"] == "SETTING_UP"
    with api.app.state.sessions.begin() as session:
        rows = session.execute(
            text("select meta from audit_events where action = 'vendor.time_corrected'")
        ).all()
    assert len(rows) == 1 and "old" in rows[0][0] and rows[0][0]["reason"] == "Typo"
    nobody = client.post(url(event, f"{path}"), json={"reason": "x"}, headers=headers)
    assert nobody.status_code == 403


def test_a_bay_closure_marks_slots_stale_and_queues_one_replan(api):
    event, (vendor,), _, _ = live(api)
    before = revision(api, event)
    closed = disrupt(
        api, event, "BAY_CLOSED", BAY, {"reason": "Equipment problem", "until_at": None}
    )
    assert closed.status_code == 200, closed.text
    result = closed.json()
    assert result["planning_revision"] == before + 1 and result["job_id"]
    assert result["affected_vendor_ids"] == [vendor]
    assert slot(api, event, vendor)["validity"] == "STALE"
    assert slot(api, event, vendor)["stale_reason"] == "BAY_CLOSED"
    notes = participant(api, event, "VENDOR", vendor)[0].get(url(event, "/notifications"))
    assert "PLAN_STALE" in [n["kind"] for n in notes.json()["items"]]
    assert "because the loading bay is closed" in notes.json()["items"][0]["payload"]["message"]
    assert slot(api, event, vendor)["explanation"].endswith("the loading bay is closed.")
    job = get(api, event, f"/schedule-jobs/{result['job_id']}").json()
    assert job["cause_text"] == "A loading bay was closed."
    first = run_job(api, event, result["job_id"])
    assert first["assignments"][0]["classification"] == "UNSCHEDULED"
    assert first["diff"][0]["explanation"] == first["assignments"][0]["explanation"]

    reopened = disrupt(api, event, "BAY_REOPENED", BAY)
    assert reopened.status_code == 200 and reopened.json()["job_id"]
    jobs = get(api, event, "/schedule-jobs").json()["items"]
    live_jobs = [j for j in jobs if j["status"] in ("QUEUED", "RUNNING")]
    assert len(live_jobs) == 1 and live_jobs[0]["job_id"] == reopened.json()["job_id"]
    healed = run_job(api, event, reopened.json()["job_id"])
    assert healed["assignments"][0]["classification"] == "ON_TIME"
    assert healed["kind"] == "REPLAN"
    assert publish(api, event, healed).status_code == 200
    assert slot(api, event, vendor)["validity"] == "VALID"
    listed = get(api, event, "/disruptions").json()["items"]
    assert [d["type"] for d in listed] == ["BAY_REOPENED", "BAY_CLOSED"]


def test_a_replan_keeps_finished_work_and_the_occupied_bay(api):
    event, (done, busy, waiting), _, _ = live(api, vendors=3)
    for vendor in (done, busy, waiting):
        client, headers = participant(api, event, "VENDOR", vendor)
        client.post(url(event, f"/vendors/{vendor}/check-in"), json={}, headers=headers)
    first = call(api, event, done).json()
    for step in ("start", "finish"):
        post(
            api, event, f"/vendors/{done}/unloading/{step}", {"operation_id": first["operation_id"]}
        )
    second = call(api, event, busy).json()
    post(api, event, f"/vendors/{busy}/unloading/start", {"operation_id": second["operation_id"]})
    overrun = datetime.now(UTC) + timedelta(minutes=70)
    result = disrupt(
        api, event, "UNLOAD_OVERRUN", second["operation_id"], {"expected_end_at": iso(overrun)}
    )
    assert result.status_code == 200, result.text
    assert slot(api, event, waiting)["validity"] == "STALE" and result.json()["job_id"]
    plan = run_job(api, event, result.json()["job_id"])
    by_vendor = {a["vendor_id"]: a for a in plan["assignments"]}
    assert set(by_vendor) == {done, busy, waiting}
    start = datetime.fromisoformat(by_vendor[waiting]["unload_start_at"])
    assert start >= overrun.replace(microsecond=0) - timedelta(seconds=1)
    assert publish(api, event, plan).status_code == 200
    assert slot(api, event, done)["classification"] == "ON_TIME"
    assert current_vendor(api, event, done)["status"] == "SETTING_UP"
    assert current_vendor(api, event, busy)["status"] == "UNLOADING"


def test_an_unavailable_helper_is_not_assigned_in_a_replan(api):
    event, (vendor,), (helper, spare), _ = live(api, helpers=2, helpers_required=1)
    assigned = slot(api, event, vendor)["volunteer_ids"][0]
    other = spare if assigned == helper else helper
    off = post(api, event, f"/volunteers/{assigned}/availability", {"available": False})
    assert off.status_code == 200
    jobs = get(api, event, "/schedule-jobs").json()["items"]
    pending = next(j for j in jobs if j["status"] == "QUEUED")
    plan = run_job(api, event, pending["job_id"])
    assert plan["assignments"][0]["volunteer_ids"] == [other]


def test_a_stale_proposal_cannot_be_published(api):
    event, (vendor,), _, _ = live(api)
    closed = disrupt(api, event, "BAY_CLOSED", BAY, {"reason": "x", "until_at": None})
    plan = run_job(api, event, closed.json()["job_id"])
    reopened = disrupt(api, event, "BAY_REOPENED", BAY)
    assert reopened.status_code == 200
    stale = publish(api, event, plan)
    assert stale.status_code == 409 and stale.json()["error"]["code"] == "STALE_REVISION"


def test_a_replaced_plan_shows_no_changes(api):
    event, (vendor,), _, base = live(api)
    was = slot(api, event, vendor)
    later = datetime.fromisoformat(was["unload_start_at"]) + timedelta(minutes=30)
    moved = post(
        api,
        event,
        "/schedules/manual-proposal",
        {
            "expected_revision": revision(api, event),
            "base_schedule_id": published(api, event)["id"],
            "changes": [
                {
                    "vendor_id": vendor,
                    "bay_id": BAY,
                    "unload_start_at": iso(later),
                    "volunteer_ids": [],
                }
            ],
        },
    )
    assert moved.status_code == 201, moved.text
    assert moved.json()["diff"], "a proposal shows what it would change"
    assert publish(api, event, moved.json()).status_code == 200
    # Comparing the old plan with the newer live one would read every change backwards.
    old = get(api, event, f"/schedules/{base['id']}").json()
    assert old["status"] == "SUPERSEDED" and old["diff"] == []


def test_a_proposal_that_conflicts_with_a_called_vendor_is_rejected(api):
    event, (first, second), _, base = live(api, vendors=2)
    one, two = slot(api, event, first), slot(api, event, second)
    swap = post(
        api,
        event,
        "/schedules/manual-proposal",
        {
            "expected_revision": revision(api, event),
            "base_schedule_id": published(api, event)["id"],
            "changes": [
                {
                    "vendor_id": second,
                    "bay_id": BAY,
                    "unload_start_at": one["unload_start_at"],
                    "volunteer_ids": [],
                },
                {
                    "vendor_id": first,
                    "bay_id": BAY,
                    "unload_start_at": two["unload_start_at"],
                    "volunteer_ids": [],
                },
            ],
        },
    )
    assert swap.status_code == 201, swap.text
    client, headers = participant(api, event, "VENDOR", first)
    client.post(url(event, f"/vendors/{first}/check-in"), json={}, headers=headers)
    before = revision(api, event)
    assert call(api, event, first).status_code == 200  # a call does not move the revision
    assert revision(api, event) == before
    refused = publish(api, event, swap.json())
    assert refused.status_code == 409 and refused.json()["error"]["code"] == "STALE_ASSIGNMENT"
    assert "BAY_OCCUPIED" in refused.json()["error"]["details"]["reasons"]


def test_a_bay_closed_during_unloading_needs_onsite_help(api):
    event, (vendor,), _, _ = live(api)
    client, headers = participant(api, event, "VENDOR", vendor)
    client.post(url(event, f"/vendors/{vendor}/check-in"), json={}, headers=headers)
    op = call(api, event, vendor).json()
    post(api, event, f"/vendors/{vendor}/unloading/start", {"operation_id": op["operation_id"]})
    closed = disrupt(api, event, "BAY_CLOSED", BAY, {"reason": "Blocked", "until_at": None})
    assert closed.status_code == 200
    assert closed.json()["requires_onsite_intervention"] == [op["operation_id"]]
    assert current_vendor(api, event, vendor)["status"] == "UNLOADING"


def test_requirement_corrections_follow_the_rules(api):
    event, (vendor, other), _, _ = live(api, vendors=2)
    before = revision(api, event)
    setup = disrupt(api, event, "REQUIREMENT_CORRECTION", vendor, {"setup_min": 45})
    assert setup.status_code == 200, setup.text
    assert current_vendor(api, event, vendor)["setup_min"] == 45
    assert revision(api, event) == before and setup.json()["job_id"] is None
    assert slot(api, event, vendor)["estimated_ready_at"].startswith(
        (
            datetime.fromisoformat(slot(api, event, vendor)["unload_end_at"])
            + timedelta(minutes=45)
        ).isoformat()[:16]
    )
    longer = disrupt(api, event, "REQUIREMENT_CORRECTION", vendor, {"unload_min": 40})
    assert longer.status_code == 200 and longer.json()["job_id"]
    assert revision(api, event) == before + 1
    power = disrupt(api, event, "REQUIREMENT_CORRECTION", other, {"requires_electricity": True})
    assert power.status_code == 409 and power.json()["error"]["code"] == "INCOMPATIBLE_STALL"
    assert current_vendor(api, event, other)["requires_electricity"] is False
    client, headers = participant(api, event, "VENDOR", other)
    client.post(url(event, f"/vendors/{other}/check-in"), json={}, headers=headers)
    assert call(api, event, other).status_code in (200, 409)
    if current_vendor(api, event, other)["status"] == "CALLED":
        fixed = disrupt(api, event, "REQUIREMENT_CORRECTION", other, {"unload_min": 5})
        assert fixed.status_code == 409
        assert (
            disrupt(api, event, "REQUIREMENT_CORRECTION", other, {"setup_min": 20}).status_code
            == 200
        )


def test_a_deadline_change_is_checked_and_can_stale_slots(api):
    event, (vendor,), _, _ = live(api)
    now = datetime.now(UTC)
    bad = disrupt(
        api,
        event,
        "DEADLINE_CHANGED",
        event["id"],
        {
            "load_in_end_at": iso(now + timedelta(hours=6)),
            "opening_at": iso(now + timedelta(hours=4)),
        },
    )
    assert bad.status_code == 422
    start = datetime.fromisoformat(slot(api, event, vendor)["unload_start_at"])
    tight = disrupt(
        api,
        event,
        "DEADLINE_CHANGED",
        event["id"],
        {"load_in_end_at": iso(start + timedelta(minutes=5))},
    )
    assert tight.status_code == 200 and tight.json()["job_id"]
    assert slot(api, event, vendor)["validity"] == "STALE"


def test_a_much_later_eta_stales_the_slot_but_a_small_one_does_not(api):
    event, (vendor,), _, _ = live(api)
    client, headers = participant(api, event, "VENDOR", vendor)
    path = url(event, f"/vendors/{vendor}/eta")
    before = revision(api, event)
    start = datetime.fromisoformat(slot(api, event, vendor)["unload_start_at"])
    early = client.post(path, json={"eta_at": iso(start - timedelta(minutes=1))}, headers=headers)
    assert early.status_code == 200 and revision(api, event) == before
    late = client.post(path, json={"eta_at": iso(start + timedelta(minutes=90))}, headers=headers)
    assert late.status_code == 200, late.text
    assert revision(api, event) == before + 1 and slot(api, event, vendor)["validity"] == "STALE"


def test_setup_issue_reports_notify_without_changing_the_plan(api):
    event, (vendor,), _, _ = live(api)
    client, headers = participant(api, event, "VENDOR", vendor)
    before = revision(api, event)
    sent = client.post(
        url(event, f"/vendors/{vendor}/report-issue"),
        json={"description": "No power at my stall"},
        headers=headers,
    )
    assert sent.status_code == 201, sent.text
    assert revision(api, event) == before and slot(api, event, vendor)["validity"] == "VALID"
    reports = get(api, event, "/vendor-reports").json()["items"]
    assert [r["description"] for r in reports] == ["No power at my stall"]
    notes = get(api, event, "/notifications").json()["items"]
    assert "SETUP_ISSUE_REPORTED" in [n["kind"] for n in notes]
    assert client.get(url(event, "/vendor-reports")).status_code == 403
    assert get(api, event, "/operations").json()["setup_issue_report_count"] == 1


def test_the_operations_snapshot_shows_everything_at_once(api):
    event, (vendor,), (helper,), plan = live(api, helpers_required=1)
    client, headers = participant(api, event, "VENDOR", vendor)
    client.post(url(event, f"/vendors/{vendor}/check-in"), json={}, headers=headers)
    op = call(api, event, vendor).json()
    snap = get(api, event, "/operations").json()
    assert snap["stage"] == "SETUP_ACTIVE" and snap["server_time"]
    assert snap["counts"]["vendors_by_status"] == {"CALLED": 1}
    assert snap["forecast"] == {"on_time_count": 1, "late_count": 0, "unscheduled_count": 0}
    assert snap["vendors"][0]["status"] == "CALLED"
    assert (
        snap["bays"][0]["operation_id"] == op["operation_id"] and snap["bays"][0]["closed"] is False
    )
    assert snap["volunteers"][0]["busy"] is True and snap["volunteers"][0]["volunteer_id"] == helper
    assert snap["active_operations"][0]["state"] == "CALLED"
    assert snap["published_schedule"]["id"] == plan["id"]
    assert snap["latest_job"]["status"] == "DONE"
    assert client.get(url(event, "/operations")).status_code == 403


def test_closing_waits_for_unfinished_unloading_and_calls_stop_when_open(api):
    event, (first, second), _, _ = live(api, vendors=2)
    for vendor in (first, second):
        client, headers = participant(api, event, "VENDOR", vendor)
        client.post(url(event, f"/vendors/{vendor}/check-in"), json={}, headers=headers)
    op = call(api, event, first).json()
    move = lambda stage: post(  # noqa: E731
        api,
        event,
        "/transition",
        {"target_stage": stage, "expected_revision": revision(api, event)},
    )
    assert move("OPEN").status_code == 200
    assert call(api, event, second).status_code == 409
    closing = move("CLOSED")
    assert closing.status_code == 409 and closing.json()["error"]["details"]["blockers"]
    gone = post(api, event, f"/vendors/{first}/retract-call", {"reason": "Event opened"})
    assert gone.status_code == 200
    assert op["operation_id"]
    assert move("CLOSED").status_code == 200


def test_the_database_itself_refuses_a_double_booking(api):
    event, (vendor,), (helper,), _ = live(api, helpers_required=1)
    client, headers = participant(api, event, "VENDOR", vendor)
    client.post(url(event, f"/vendors/{vendor}/check-in"), json={}, headers=headers)
    assert call(api, event, vendor).status_code == 200
    with pytest.raises(IntegrityError), api.app.state.sessions.begin() as session:
        session.execute(
            text(
                "insert into active_helper_assignments "
                "(id, event_id, volunteer_id, operation_id, state) "
                "select gen_random_uuid(), event_id, volunteer_id, operation_id, 'RESERVED' "
                "from active_helper_assignments limit 1"
            )
        )
    with pytest.raises(IntegrityError), api.app.state.sessions.begin() as session:
        session.execute(
            text(
                "insert into unloading_operations "
                "(id, event_id, vendor_id, layout_version_id, bay_id, "
                "schedule_version_id, state, called_at, expected_end_at) "
                "select gen_random_uuid(), event_id, vendor_id, layout_version_id, bay_id, "
                "schedule_version_id, 'CALLED', now(), now() from unloading_operations limit 1"
            )
        )


def test_participants_cannot_run_the_operation_for_someone_else(api):
    event, (first, second), _, _ = live(api, vendors=2)
    client, headers = participant(api, event, "VENDOR", first)
    other = client.post(url(event, f"/vendors/{second}/check-in"), json={}, headers=headers)
    assert other.status_code == 404
    for tail in ("/retract-call", "/unloading/start", "/unloading/finish"):
        refused = client.post(url(event, f"/vendors/{first}{tail}"), json={}, headers=headers)
        assert refused.status_code == 403
    assert client.get(url(event, "/disruptions")).status_code == 403
    assert client.post(url(event, "/disruptions"), json={}, headers=headers).status_code == 403


def test_operations_work_before_a_venue_is_published(api):
    event = api.event(stage="DRAFT")
    response = api.http.get(f"/api/v1/events/{event['id']}/operations", headers=bearer())
    assert response.status_code == 200, response.text
    assert response.json()["bays"] == []


def test_closing_ends_participant_sessions_and_unused_invitations(api, db):
    event, (vendor,), (helper,), _ = live(api)
    client, _ = participant(api, event, "VENDOR", vendor)
    unused = post(api, event, "/invitations", {"subject_type": "VOLUNTEER", "subject_id": helper})
    assert client.get("/api/v1/auth/session").status_code == 200
    for stage in ("OPEN", "CLOSED"):
        body = {"target_stage": stage, "expected_revision": revision(api, event)}
        assert post(api, event, "/transition", body).status_code == 200
    ended = client.get("/api/v1/auth/session")
    assert ended.status_code == 401 and ended.json()["error"]["code"] == "SESSION_EXPIRED"
    late = api.participant().post(
        "/api/v1/auth/invitations/exchange",
        json={"token": unused.json()["token"]},
        headers={"Origin": "http://testserver"},
    )
    assert late.status_code == 401


def test_a_proposal_reports_what_now_stops_it_being_published(api):
    event, (first, second), _, _ = live(api, vendors=2)
    made = post(
        api,
        event,
        "/schedules/manual-proposal",
        {
            "expected_revision": revision(api, event),
            "base_schedule_id": published(api, event)["id"],
            "changes": [
                {
                    "vendor_id": second,
                    "bay_id": BAY,
                    "unload_start_at": slot(api, event, first)["unload_start_at"],
                    "volunteer_ids": [],
                },
                {
                    "vendor_id": first,
                    "bay_id": BAY,
                    "unload_start_at": slot(api, event, second)["unload_start_at"],
                    "volunteer_ids": [],
                },
            ],
        },
    ).json()
    view = lambda: get(api, event, f"/schedules/{made['id']}").json()  # noqa: E731
    assert view()["publish_blockers"] == []
    client, headers = participant(api, event, "VENDOR", first)
    client.post(url(event, f"/vendors/{first}/check-in"), json={}, headers=headers)
    assert call(api, event, first).status_code == 200
    assert "BAY_OCCUPIED" in view()["publish_blockers"]
