from tests.conftest import bearer
from tests.integration.helpers import (
    add_vendor,
    add_volunteer,
    current,
    participant,
    requirements,
    url,
)


def test_vendor_needs_only_name_and_category_then_completes_details(api):
    event = api.event()
    created = api.http.post(
        url(event, "/vendors"), json={"name": "Tea", "category": "FOOD"}, headers=bearer()
    )
    assert created.status_code == 201, created.text
    vendor = created.json()
    assert vendor["status"] == "INVITED" and vendor["unload_min"] is None
    client, headers = participant(api, event, "VENDOR", vendor["id"])
    own = url(event, f"/vendors/{vendor['id']}")
    before = current(api, event)["planning_revision"]
    done = client.patch(own, json=requirements(event), headers=headers)
    assert done.status_code == 200, done.text
    assert done.json()["unload_min"] == 20
    assert current(api, event)["planning_revision"] == before + 1
    assert client.patch(own, json={"status": "ALLOCATED"}, headers=headers).status_code == 422
    assert client.patch(own, json={"name": None}, headers=headers).status_code == 422
    other = add_vendor(api, event, "Other")
    assert client.get(url(event, f"/vendors/{other}")).status_code == 404
    assert client.get(url(event, "/vendors")).status_code == 403


def test_accept_decline_and_cancel(api):
    event = api.event()
    vendor = add_vendor(api, event, confirmed=False)
    client, headers = participant(api, event, "VENDOR", vendor)
    respond = url(event, f"/vendors/{vendor}/respond")
    declined = client.post(respond, json={"accepted": False}, headers=headers)
    assert declined.json()["status"] == "DECLINED"
    again = client.post(respond, json={"accepted": True}, headers=headers)
    assert again.json()["status"] == "CONFIRMED"
    assert client.post(respond, json={"accepted": False}, headers=headers).status_code == 409
    cancel = url(event, f"/vendors/{vendor}/cancel")
    done = client.post(cancel, json={"reason": "Ill"}, headers=headers)
    assert done.json()["status"] == "CANCELLED"
    assert client.post(respond, json={"accepted": True}, headers=headers).status_code == 409


def test_list_filters(api):
    event = api.event()
    add_vendor(api, event, "A", category="FOOD")
    add_vendor(api, event, "B", confirmed=False)
    listed = api.http.get(url(event, "/vendors?status=CONFIRMED"), headers=bearer()).json()
    assert [v["name"] for v in listed["items"]] == ["A"]
    listed = api.http.get(url(event, "/vendors?category=CRAFT"), headers=bearer()).json()
    assert [v["name"] for v in listed["items"]] == ["B"]


def test_volunteer_details_and_availability(api):
    event = api.event()
    helper = add_volunteer(api, event)
    bad = {"name": "X", "shift_start_at": event["end_at"], "shift_end_at": event["setup_start_at"]}
    assert api.http.post(url(event, "/volunteers"), json=bad, headers=bearer()).status_code == 422
    client, headers = participant(api, event, "VOLUNTEER", helper)
    own = url(event, f"/volunteers/{helper}")
    assert client.patch(own, json={"name": "Me"}, headers=headers).status_code == 403
    off = client.post(f"{own}/availability", json={"available": False}, headers=headers)
    assert off.status_code == 200 and off.json()["available"] is False
    on = client.post(f"{own}/availability", json={"available": True}, headers=headers)
    assert on.json()["available"] is True
    listed = api.http.get(url(event, "/volunteers"), headers=bearer()).json()["items"]
    assert [v["id"] for v in listed] == [helper]
    patched = api.http.patch(own, json={"active": False}, headers=bearer())
    assert patched.json()["active"] is False


def test_bidding_routes_need_an_auction_first(api):
    event = api.event()
    response = api.http.post(
        url(event, "/auction/open"), json={"expected_revision": 0}, headers=bearer()
    )
    assert response.status_code == 409
    assert response.json()["error"]["code"] == "NO_AUCTION"
