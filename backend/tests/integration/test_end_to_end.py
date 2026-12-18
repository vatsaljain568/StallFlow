"""One whole synthetic event, driven only through the HTTP API and the worker.

It follows the planned order of a real day: setup, arrivals, unloading, a bay closure with a
replan, opening, help requests, analytics and closing. Each step is also covered in depth in the
feature test files; this test proves they work together.
"""

from tests.conftest import bearer
from tests.integration.helpers import BAY, current, participant, url
from tests.integration.test_assistance import ask, assign
from tests.integration.test_operations import call, disrupt, get, live, post, published, run_job
from tests.integration.test_scheduling import publish


def check_in(api, event, vendor):
    client, headers = participant(api, event, "VENDOR", vendor)
    reply = client.post(url(event, f"/vendors/{vendor}/check-in"), json={}, headers=headers)
    assert reply.status_code == 200, reply.text


def unload(api, event, vendor):
    operation = call(api, event, vendor)
    assert operation.status_code == 200, operation.text
    body = {"operation_id": operation.json()["operation_id"]}
    assert post(api, event, f"/vendors/{vendor}/unloading/start", body).status_code == 200
    assert post(api, event, f"/vendors/{vendor}/unloading/finish", body).status_code == 200
    client, headers = participant(api, event, "VENDOR", vendor)
    ready = client.post(url(event, f"/vendors/{vendor}/ready"), json={}, headers=headers)
    assert ready.json()["status"] == "READY", ready.text


def test_a_whole_event_runs_from_setup_to_close(api):
    event, (first, second, third), crew, _ = live(api, vendors=3, helpers=2, helpers_required=1)
    for vendor in (first, second, third):
        check_in(api, event, vendor)

    unload(api, event, first)  # the first vendor is fully set up before anything goes wrong

    closed = disrupt(api, event, "BAY_CLOSED", BAY, {"reason": "Flooded", "until_at": None})
    assert closed.status_code == 200, closed.text
    assert {a["validity"] for a in published(api, event)["assignments"]} >= {"STALE"}
    reopened = disrupt(api, event, "BAY_REOPENED", BAY)
    plan = run_job(api, event, reopened.json()["job_id"])
    assert plan["kind"] == "REPLAN"
    kept = next(a for a in plan["assignments"] if a["vendor_id"] == first)
    assert kept["unload_start_at"] is not None  # finished work stays in the plan
    assert publish(api, event, plan).status_code == 200

    later = sorted(
        (a for a in published(api, event)["assignments"] if a["vendor_id"] != first),
        key=lambda a: a["unload_start_at"],
    )
    assert {a["vendor_id"] for a in later} == {second, third}
    for slot in later:  # in the new plan's order, so no one jumps the queue
        unload(api, event, slot["vendor_id"])

    opened = post(
        api,
        event,
        "/transition",
        {"target_stage": "OPEN", "expected_revision": current(api, event)["planning_revision"]},
    )
    assert opened.status_code == 200 and opened.json()["actual_opened_at"]

    _, _, asked = ask(api, event, first)
    assert asked.status_code == 201, asked.text
    request = asked.json()["id"]
    assert assign(api, event, request, [crew[0]]).status_code == 200
    helper, headers = participant(api, event, "VOLUNTEER", crew[0])
    done = helper.post(
        url(event, f"/assistance/{request}/resolve"),
        json={"resolution_note": "Fixed"},
        headers=headers,
    )
    assert done.status_code == 200

    report = api.http.get(url(event, "/analytics"), headers=bearer()).json()
    assert report["actual"]["vendors_total"] == 3 and report["actual"]["ready_count"] == 3
    assert report["actual"]["ready_before_opening_count"] == 3
    assert report["actual"]["wait_min"]["sample_size"] == 3
    assert report["schedule"]["published_versions"] == 2 and report["schedule"]["replans"] == 1
    assert report["assistance"]["resolved_count"] == 1
    assert report["unresolved"]["disruption_count"] == 2
    assert report["unresolved"]["unfinished_unloading"] == 0

    summary = get(api, event, "/operations").json()
    assert summary["stage"] == "OPEN" and summary["counts"]["ready_count"] == 3

    shut = post(
        api,
        event,
        "/transition",
        {"target_stage": "CLOSED", "expected_revision": current(api, event)["planning_revision"]},
    )
    assert shut.status_code == 200 and shut.json()["stage"] == "CLOSED"
