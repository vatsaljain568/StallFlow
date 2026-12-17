import threading

from tests.conftest import bearer
from tests.integration.helpers import (
    STALL_A,
    STALL_B,
    STALL_R,
    add_vendor,
    add_volunteer,
    current,
    finalize,
    participant,
    preview,
    publish_venue,
    url,
)


def setup(api):
    event = api.event()
    publish_venue(api, event)
    return event


def pairs(candidate):
    return {a["vendor_id"]: a["stall_id"] for a in candidate["assignments"]}


def test_preview_respects_needs_and_explains_the_unmatched(api):
    event = setup(api)
    power = add_vendor(api, event, "Power", requires_electricity=True)
    big = add_vendor(api, event, "Big", required_width_m=5, required_length_m=4)
    huge = add_vendor(api, event, "Huge", required_width_m=9, required_length_m=9)
    spare = add_vendor(api, event, "Spare", requires_electricity=True)
    blank = api.http.post(
        url(event, "/vendors"), json={"name": "Blank", "category": "CRAFT"}, headers=bearer()
    ).json()["id"]
    api.http.post(
        url(event, f"/vendors/{blank}/respond"), json={"accepted": True}, headers=bearer()
    )
    candidate = preview(api, event, seed=1).json()
    matched = pairs(candidate)
    assert matched[big] == STALL_B and STALL_R not in matched.values()
    assert len(matched) == 2 and (power in matched) != (spare in matched)
    reasons = {u["vendor_id"]: u["reason"] for u in candidate["unmatched"]}
    assert reasons[huge] == "NO_COMPATIBLE_STALL" and reasons[blank] == "REQUIREMENTS_INCOMPLETE"
    assert set(reasons.values()) >= {"CAPACITY_SHORTAGE"}
    assert preview(api, event, seed=1).json()["assignments"] == candidate["assignments"]


def test_pins_are_checked(api):
    event = setup(api)
    power = add_vendor(api, event, requires_electricity=True)
    pin = {"vendor_id": power, "stall_id": STALL_R, "source": "RESERVED"}
    candidate = preview(api, event, pins=[pin]).json()
    assert pairs(candidate) == {power: STALL_R}
    wrong = {"vendor_id": power, "stall_id": STALL_B, "source": "STANDARD"}
    response = preview(api, event, pins=[wrong])
    assert response.json()["error"]["code"] == "INCOMPATIBLE_STALL"
    as_standard = {**pin, "source": "STANDARD"}
    assert preview(api, event, pins=[as_standard]).json()["error"]["code"] == "STALL_UNAVAILABLE"


def test_finalise_needs_exclusions_then_commits_once(api):
    event = setup(api)
    first = add_vendor(api, event, "One")
    second = add_vendor(api, event, "Two")
    third = add_vendor(api, event, "Three")
    candidate = preview(api, event).json()
    left = candidate["unmatched"][0]["vendor_id"]
    refused = finalize(api, event, candidate)
    assert refused.status_code == 422, refused.text
    done = finalize(api, event, candidate, [left], key="k1")
    assert done.status_code == 200, done.text
    assert current(api, event)["stage"] == "ALLOCATION_FINALIZED"
    replay = finalize(api, event, candidate, [left], key="k1")
    assert replay.json() == done.json()
    assert finalize(api, event, candidate, [], key="k1").status_code == 409
    listed = api.http.get(url(event, "/allocations"), headers=bearer()).json()["items"]
    assert len({a["stall_id"] for a in listed}) == len(listed) == 2
    states = {
        v["id"]: v["status"]
        for v in api.http.get(url(event, "/vendors"), headers=bearer()).json()["items"]
    }
    assert states[left] == "CONFIRMED"
    assert [states[v] for v in (first, second, third) if v != left] == ["ALLOCATED"] * 2


def test_stale_preview_is_rejected(api):
    event = setup(api)
    add_vendor(api, event)
    candidate = preview(api, event).json()
    add_vendor(api, event, "Late")
    assert finalize(api, event, candidate).json()["error"]["code"] == "STALE_REVISION"
    current_revision = current(api, event)["planning_revision"]
    assert finalize(api, event, candidate, revision=current_revision).status_code == 409


def test_concurrent_finalisation_has_one_winner(api):
    event = setup(api)
    add_vendor(api, event)
    candidate = preview(api, event).json()
    results = []
    threads = [
        threading.Thread(target=lambda: results.append(finalize(api, event, candidate).status_code))
        for _ in range(4)
    ]
    for thread in threads:
        thread.start()
    for thread in threads:
        thread.join()
    assert sorted(results) == [200, 409, 409, 409]


def test_vendor_sees_own_stall_fee_compatibility_and_helper(api):
    event = setup(api)
    helper = add_volunteer(api, event, share_contact=True, contact_phone="000")
    zone = api.http.post(
        url(event, "/zones"),
        json={"name": "North", "primary_volunteer_id": helper},
        headers=bearer(),
    ).json()
    assert zone["name"] == "North"
    vendor = add_vendor(api, event, requires_water=True)
    client, _ = participant(api, event, "VENDOR", vendor)
    views = {
        e["id"]: e.get("vendor_view") for e in client.get(url(event, "/venue")).json()["elements"]
    }
    assert views[STALL_A]["compatible"] is False
    assert views[STALL_A]["incompatibility_reasons"] == ["MISSING_WATER"]
    assert views[STALL_B] == {
        "availability": "AVAILABLE",
        "compatible": True,
        "incompatibility_reasons": [],
    }
    finalize(api, event, preview(api, event).json())
    own = client.get(url(event, f"/vendors/{vendor}/allocation")).json()
    assert own["allocation"]["stall_id"] == STALL_B
    assert own["allocation"]["total_paise"] == 500000
    views = {
        e["id"]: e.get("vendor_view") for e in client.get(url(event, "/venue")).json()["elements"]
    }
    assert views[STALL_B]["availability"] == "UNAVAILABLE"


def test_cancel_no_show_and_reinstate(api):
    event = setup(api)
    vendor = add_vendor(api, event, requires_electricity=True)
    finalize(api, event, preview(api, event).json())
    base = url(event, f"/vendors/{vendor}")
    gone = api.http.post(f"{base}/no-show", json={"reason": "Absent"}, headers=bearer())
    assert gone.json()["status"] == "NO_SHOW"
    allocation = api.http.get(f"{base}/allocation", headers=bearer()).json()
    assert allocation["allocation"] is None
    back = api.http.post(
        f"{base}/reinstate",
        json={"reason": "Arrived", "expected_revision": current(api, event)["planning_revision"]},
        headers=bearer(),
    )
    assert back.status_code == 200, back.text
    assert back.json()["status"] == "ALLOCATED"
    api.http.post(f"{base}/cancel", json={"reason": "Left"}, headers=bearer())
    listed = api.http.get(url(event, "/allocations"), headers=bearer()).json()["items"]
    assert [a["status"] for a in listed] == ["RELEASED", "RELEASED"]
    edit = api.http.patch(base, json={"unload_min": 5}, headers=bearer())
    assert edit.status_code == 409
