import uuid

from sqlalchemy import text

from app.worker.__main__ import run_once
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
    url,
)


def allocated_event(api, helpers_required=1):
    event = api.event()
    publish_venue(api, event)
    vendor = add_vendor(api, event, helpers_required=helpers_required)
    helper = add_volunteer(api, event)
    assert finalize(api, event, preview(api, event).json()).status_code == 200
    return event, vendor, helper


def generate(api, event, kind="INITIAL"):
    return api.http.post(
        url(event, "/schedules/generate"),
        json={"kind": kind, "expected_revision": current(api, event)["planning_revision"]},
        headers=bearer(),
    )


def run_worker(api):
    while run_once(api.app.state.sessions, api.app.state.settings):
        pass


def proposal(api, event):
    job = generate(api, event)
    assert job.status_code == 202, job.text
    run_worker(api)
    job = api.http.get(url(event, f"/schedule-jobs/{job.json()['job_id']}"), headers=bearer())
    assert job.json()["status"] == "DONE", job.text
    return api.http.get(
        url(event, f"/schedules/{job.json()['proposal_id']}"), headers=bearer()
    ).json()


def publish(api, event, schedule, key=None, revision=None):
    return api.http.post(
        url(event, f"/schedules/{schedule['id']}/publish"),
        json={"expected_revision": revision or schedule["base_revision"]},
        headers={**bearer(), "Idempotency-Key": key or str(uuid.uuid4())},
    )


def test_generate_publish_read_and_acknowledge(api):
    event, vendor, helper = allocated_event(api)
    client, headers = participant(api, event, "VENDOR", vendor)
    helper_client, _ = participant(api, event, "VOLUNTEER", helper)
    own = url(event, f"/vendors/{vendor}/schedule")
    assert client.get(own).json()["assignment"] is None
    published_url = url(event, "/schedules/published")
    assert api.http.get(published_url, headers=bearer()).json() == {"schedule": None}

    plan = proposal(api, event)
    assert plan["status"] == "PROPOSED" and plan["solver_status"] == "OPTIMAL"
    assignment = plan["assignments"][0]
    assert assignment["bay_id"] == BAY and assignment["volunteer_ids"] == [helper]
    assert assignment["classification"] == "ON_TIME"
    assert plan["metrics"] == {"scheduled_count": 1, "on_time_count": 1, "unassigned_count": 0}

    move = api.http.post(
        url(event, "/transition"),
        json={"target_stage": "SETUP_ACTIVE", "expected_revision": plan["base_revision"]},
        headers=bearer(),
    )
    assert move.status_code == 409
    done = publish(api, event, plan, key="p1")
    assert done.status_code == 200, done.text
    assert publish(api, event, plan, key="p1").json() == done.json()

    seen = client.get(own).json()
    assert seen["assignment"]["bay_code"] == "B1" and seen["assignment"]["helper_count"] == 1
    assert "volunteer_ids" not in seen["assignment"]
    ack = client.post(f"{own}/ack", json={"schedule_id": plan["id"]}, headers=headers)
    assert ack.status_code == 200 and ack.json()["acknowledged_at"]
    full = api.http.get(published_url, headers=bearer()).json()["schedule"]
    assert full["assignments"][0]["validity"] == "VALID"
    notes = client.get(url(event, "/notifications")).json()["items"]
    assert [n["kind"] for n in notes] == ["SCHEDULE_UPDATED"]
    tasks = helper_client.get(url(event, f"/volunteers/{helper}/tasks")).json()["items"]
    assert [(t["type"], t["state"], t["vendor_id"]) for t in tasks] == [
        ("UNLOADING", "PLANNED", vendor)
    ]
    assert client.get(url(event, f"/volunteers/{helper}/tasks")).status_code == 403
    move = api.http.post(
        url(event, "/transition"),
        json={
            "target_stage": "SETUP_ACTIVE",
            "expected_revision": current(api, event)["planning_revision"],
        },
        headers=bearer(),
    )
    assert move.status_code == 200, move.text


def test_a_change_after_proposing_makes_it_unpublishable(api):
    event, _, _ = allocated_event(api)
    plan = proposal(api, event)
    add_volunteer(api, event, "Second")
    refused = publish(api, event, plan)
    assert refused.status_code == 409 and refused.json()["error"]["code"] == "STALE_REVISION"


def test_queued_job_for_an_old_revision_is_marked_stale(api):
    event, _, _ = allocated_event(api)
    job = generate(api, event).json()["job_id"]
    assert generate(api, event).json()["job_id"] == job  # coalesced
    add_volunteer(api, event, "Second")
    run_worker(api)
    status = api.http.get(url(event, f"/schedule-jobs/{job}"), headers=bearer()).json()
    assert status["status"] == "STALE" and status["proposal_id"] is None
    listed = api.http.get(url(event, "/schedule-jobs?status=STALE"), headers=bearer()).json()
    assert [j["job_id"] for j in listed["items"]] == [job]


def test_an_expired_lease_is_retried_then_given_up(api, db):
    event, _, _ = allocated_event(api)
    job = generate(api, event).json()["job_id"]
    with db.begin() as connection:
        connection.execute(
            text(
                "update scheduling_jobs set status='RUNNING', attempts=3, "
                "lease_until=now() - interval '1 minute'"
            )
        )
    run_worker(api)
    status = api.http.get(url(event, f"/schedule-jobs/{job}"), headers=bearer()).json()
    assert status["status"] == "FAILED" and status["error_code"] == "ATTEMPTS_EXHAUSTED"


def test_manual_change_is_validated(api):
    event, vendor, helper = allocated_event(api)
    plan = proposal(api, event)

    def manual(volunteers):
        return api.http.post(
            url(event, "/schedules/manual-proposal"),
            json={
                "expected_revision": plan["base_revision"],
                "base_schedule_id": plan["id"],
                "changes": [
                    {
                        "vendor_id": vendor,
                        "bay_id": BAY,
                        "unload_start_at": plan["assignments"][0]["unload_start_at"],
                        "volunteer_ids": volunteers,
                    }
                ],
            },
            headers=bearer(),
        )

    bad = manual([])
    assert bad.status_code == 422 and "HELPER_COUNT" in bad.text
    good = manual([helper])
    assert good.status_code == 201, good.text
    assert publish(api, event, good.json()).status_code == 200


def test_losing_a_helper_marks_the_published_slot_stale(api):
    event, vendor, helper = allocated_event(api)
    publish(api, event, proposal(api, event))
    api.http.post(
        url(event, f"/volunteers/{helper}/availability"),
        json={"available": False},
        headers=bearer(),
    )
    full = api.http.get(url(event, "/schedules/published"), headers=bearer()).json()["schedule"]
    assert full["assignments"][0]["validity"] == "STALE"
    client, headers = participant(api, event, "VENDOR", vendor)
    own = url(event, f"/vendors/{vendor}/schedule")
    refused = client.post(f"{own}/ack", json={"schedule_id": full["id"]}, headers=headers)
    assert refused.status_code == 409
    kinds = {n["kind"] for n in client.get(url(event, "/notifications")).json()["items"]}
    assert "PLAN_STALE" in kinds
    note = client.get(url(event, "/notifications")).json()["items"][0]
    read = client.post(url(event, f"/notifications/{note['id']}/read"), headers=headers)
    assert read.json()["read_at"]


def test_scheduling_needs_final_allocation_and_the_owner(api):
    event = api.event()
    assert generate(api, event).status_code == 409
    assert api.http.get(url(event, "/schedules"), headers=bearer("bob")).status_code == 404
