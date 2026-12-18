from tests.conftest import bearer
from tests.integration.helpers import add_volunteer, participant, url
from tests.integration.test_scheduling import (
    allocated_event,
    generate,
    proposal,
    publish,
    run_worker,
)


def updates(api, event, since=None, client=None, headers=None):
    params = {"since": since} if since else {}
    reply = (client or api.http).get(
        url(event, "/updates"), params=params, headers=headers or bearer()
    )
    assert reply.status_code == 200, reply.text
    return reply.json()


def test_the_cursor_moves_only_when_something_changed(api):
    event, _, _ = allocated_event(api)
    first = updates(api, event)
    assert first["changed"] is True and first["poll_after_seconds"] == 5
    assert first["stage"] == "ALLOCATION_FINALIZED" and first["server_time"]
    quiet = updates(api, event, first["cursor"])
    assert quiet["changed"] is False and quiet["cursor"] == first["cursor"]
    add_volunteer(api, event, "Second helper")
    after = updates(api, event, first["cursor"])
    assert after["changed"] is True and after["cursor"] != first["cursor"]


def test_work_done_by_the_worker_shows_up(api):
    event, _, _ = allocated_event(api)
    assert generate(api, event).status_code == 202
    queued = updates(api, event)["cursor"]
    run_worker(api)
    assert updates(api, event, queued)["changed"] is True


def test_a_vendor_sees_publication_and_the_organiser_sees_the_acknowledgement(api):
    event, vendor, _ = allocated_event(api)
    client, headers = participant(api, event, "VENDOR", vendor)
    mine = updates(api, event, client=client, headers=headers)
    assert mine["unread_notifications"] == 0 and mine["published_schedule_id"] is None
    plan = proposal(api, event)
    publish(api, event, plan)
    told = updates(api, event, mine["cursor"], client, headers)
    assert told["changed"] and told["published_schedule_id"] == plan["id"]
    assert told["unread_notifications"] == 1

    organiser = updates(api, event)["cursor"]
    own = url(event, f"/vendors/{vendor}/schedule")
    assert client.post(f"{own}/ack", json={"schedule_id": plan["id"]}, headers=headers).is_success
    assert updates(api, event, organiser)["changed"] is True
    note = client.get(url(event, "/notifications")).json()["items"][0]
    client.post(url(event, f"/notifications/{note['id']}/read"), headers=headers)
    assert updates(api, event, told["cursor"], client, headers)["unread_notifications"] == 0


def test_updates_are_only_for_members_of_the_event(api):
    event, vendor, _ = allocated_event(api)
    other, _, _ = allocated_event(api)
    client, headers = participant(api, event, "VENDOR", vendor)
    assert client.get(url(other, "/updates"), headers=headers).status_code == 404
    assert api.http.get(url(event, "/updates"), headers=bearer("bob")).status_code == 404
    assert api.http.get(url(event, "/updates")).status_code == 401
