import threading
import uuid

import pytest
from sqlalchemy import text

from tests.conftest import bearer

STALL = "00000000-0000-4000-8000-000000000001"
BAY = "00000000-0000-4000-8000-000000000002"


def element(kind="STALL", code="S01", x=2, y=2, w=3, h=3, **extra):
    base = {"kind": kind, "x_m": x, "y_m": y, "width_m": w, "height_m": h}
    if code:
        base["code"] = code
    if kind == "STALL":
        base["properties"] = {"electricity": True, "allowed_categories": ["FOOD"]}
    if kind == "LOADING_BAY":
        base["properties"] = {"allowed_vehicle_types": ["VAN"]}
    return {**base, **extra}


def layout(*elements, **extra):
    elements = elements or (
        element(id=STALL),
        element("LOADING_BAY", "B01", 20, 15, 5, 3, id=BAY),
    )
    return {"width_m": 36, "height_m": 24, "elements": list(elements), **extra}


def path(event, tail):
    return f"/api/v1/events/{event['id']}{tail}"


def save(api, event, document=None, expected=0, user="alice"):
    return api.http.put(
        path(event, "/venue/draft"),
        json={**(document or layout()), "expected_draft_revision": expected},
        headers=bearer(user),
    )


def publish(api, event, draft_revision, revision=None):
    return api.http.post(
        path(event, "/venue/publish"),
        json={
            "expected_draft_revision": draft_revision,
            "expected_revision": revision or event["planning_revision"],
        },
        headers=bearer(),
    )


def codes(api, event, *elements):
    response = api.http.post(
        path(event, "/venue/validate"), json=layout(*elements), headers=bearer()
    )
    assert response.status_code == 200, response.text
    return sorted({issue["code"] for issue in response.json()["issues"]})


def bay(**extra):
    return element("LOADING_BAY", "B01", 20, 15, 5, 3, **extra)


@pytest.mark.parametrize(
    "extra,expected",
    [
        ([], []),
        ([element(code="S02", x=5)], []),  # touching edges is allowed
        ([element(code="S02", x=4)], ["OVERLAP"]),
        ([element(code="S02", x=34)], ["OUT_OF_BOUNDS"]),
        ([element(code="S02", x=-1, y=10)], ["OUT_OF_BOUNDS"]),
        ([element(code="S01", x=10)], ["DUPLICATE_CODE"]),
        ([element(code="S02", x=10, w=0)], ["INVALID_DIMENSIONS"]),
        ([element("WALKWAY", None, 0, 2, 36, 1)], ["OVERLAP"]),
        (
            [
                element("WALKWAY", None, 0, 8, 36, 2),
                element("WALKWAY", None, 9, 7, 2, 4),
                element("ENTRANCE", None, 0, 8, 2, 2),
            ],
            [],
        ),
        # A 6x2 element turned 90 degrees occupies a 2x6 box around the same centre.
        ([element("OBSTACLE", None, 10, 0, 6, 2)], []),
        ([element("OBSTACLE", None, 10, 0, 6, 2, rotation_deg=90)], ["OUT_OF_BOUNDS"]),
        ([element("OBSTACLE", None, 1, 6, 6, 1, rotation_deg=90)], ["OVERLAP"]),
    ],
)
def test_geometry_issues(api, extra, expected):
    event = api.event()
    assert codes(api, event, element(), bay(), *extra) == expected


def test_publishing_needs_a_stall_and_an_active_bay(api):
    event = api.event()
    assert codes(api, event, element()) == ["MISSING_REQUIREMENT"]
    closed = bay(properties={"allowed_vehicle_types": ["VAN"], "active": False})
    assert codes(api, event, element(), closed) == ["MISSING_REQUIREMENT"]


@pytest.mark.parametrize(
    "bad",
    [
        element(x=1.234),
        element(rotation_deg=360),
        element(rotation_deg=-1),
        element(rotation_deg=12.345),
        element(kind="TENT"),
        element(code=None),
        element(id=STALL, zone_id=str(uuid.uuid4())),
        element(properties={"min_bid_paise": 100}),
        element(properties={"colour": "red"}),
        element("LOADING_BAY", "B09", properties={"allowed_vehicle_types": []}),
    ],
)
def test_malformed_documents_are_rejected(api, bad):
    assert save(api, api.event(), layout(bad)).status_code == 422


def test_duplicate_element_ids_are_rejected(api):
    document = layout(element(id=STALL), element(code="S02", x=10, id=STALL))
    assert save(api, api.event(), document).status_code == 422


def test_edit_save_publish_and_read(api):
    event = api.event()
    draft_url = path(event, "/venue/draft")
    empty = api.http.get(draft_url, headers=bearer()).json()
    assert empty["draft_revision"] == 0 and empty["layout"] is None

    first = save(api, event, layout(element(id=STALL), element(code="S02", x=4), bay(id=BAY)))
    assert first.status_code == 200 and first.json()["valid"] is False
    assert publish(api, event, 1).status_code == 422

    bigger = element(code="S02", x=10, w=4, h=4)
    second = save(api, event, layout(element(id=STALL), bigger, bay(id=BAY)), expected=1).json()
    assert second["draft_revision"] == 2 and second["valid"] is True
    assert save(api, event, expected=1).json()["error"]["code"] == "STALE_REVISION"
    generated = second["layout"]["elements"][1]["id"]

    assert publish(api, event, 2, revision=99).status_code == 409
    done = publish(api, event, 2)
    assert done.status_code == 200, done.text
    assert done.json()["layout_version"] == 1
    assert done.json()["planning_revision"] == event["planning_revision"] + 1

    venue = api.http.get(path(event, "/venue"), headers=bearer()).json()
    by_id = {item["id"]: item for item in venue["elements"]}
    assert by_id[generated]["width_m"] == 4 and by_id[STALL]["code"] == "S01"
    assert by_id[BAY]["runtime"]["closed"] is False
    assert by_id[BAY]["runtime"]["availability_end_at"]


def test_republishing_keeps_old_versions_and_ids(api, db):
    event = api.event()
    save(api, event)
    revision = publish(api, event, 1).json()["planning_revision"]
    moved = layout(element(id=STALL, x=8), bay(id=BAY))
    assert save(api, event, moved, expected=1).json()["draft_revision"] == 2
    # The published venue does not change until the new draft is published.
    venue = api.http.get(path(event, "/venue"), headers=bearer()).json()
    assert venue["elements"][0]["x_m"] == 2
    assert publish(api, event, 2, revision).json()["layout_version"] == 2
    with db.connect() as connection:
        rows = connection.execute(
            text("select version, status from venue_layouts order by version")
        ).all()
        stalls = connection.execute(text("select id::text from stalls")).scalars().all()
    assert [tuple(row) for row in rows] == [(1, "SUPERSEDED"), (2, "PUBLISHED")]
    assert stalls == [STALL, STALL]


def test_concurrent_saves_only_one_wins(api):
    event = api.event()
    results = []
    threads = [
        threading.Thread(target=lambda: results.append(save(api, event).status_code))
        for _ in range(5)
    ]
    for thread in threads:
        thread.start()
    for thread in threads:
        thread.join()
    assert sorted(results) == [200, 409, 409, 409, 409]


def test_zones_are_scoped_to_the_event(api):
    event, other = api.event(), api.event()
    helper = api.subject(event["id"], "VOLUNTEER")
    stranger = api.subject(other["id"], "VOLUNTEER")
    zones = path(event, "/zones")
    bad = {"name": "North", "primary_volunteer_id": stranger}
    assert api.http.post(zones, json=bad, headers=bearer()).status_code == 404
    zone = api.http.post(
        zones, json={"name": "North", "primary_volunteer_id": helper}, headers=bearer()
    )
    assert zone.status_code == 201, zone.text
    zone_id = zone.json()["id"]
    renamed = api.http.patch(f"{zones}/{zone_id}", json={"name": "South"}, headers=bearer())
    assert renamed.json()["name"] == "South"
    assert renamed.json()["primary_volunteer_id"] == helper
    assert save(api, event, layout(element(zone_id=zone_id), bay())).status_code == 200
    assert save(api, other, layout(element(zone_id=zone_id), bay())).status_code == 422

    vendor, _, _ = api.sign_in(event["id"], "VENDOR")
    listed = vendor.get(zones).json()["items"]
    assert listed == [{"id": zone_id, "event_id": event["id"], "name": "South"}]


def test_a_zone_takes_any_number_of_general_volunteers(api):
    event, other = api.event(), api.event()
    one, two, three = [api.subject(event["id"], "VOLUNTEER") for _ in range(3)]
    stranger = api.subject(other["id"], "VOLUNTEER")
    zones = path(event, "/zones")
    bad = {"name": "East", "general_volunteer_ids": [stranger]}
    assert api.http.post(zones, json=bad, headers=bearer()).status_code == 404
    body = {"name": "East", "primary_volunteer_id": one, "general_volunteer_ids": [two, three, two]}
    zone = api.http.post(zones, json=body, headers=bearer())
    assert zone.status_code == 201, zone.text
    assert zone.json()["general_volunteer_ids"] == [two, three]
    one_zone = f"{zones}/{zone.json()['id']}"
    changed = api.http.patch(one_zone, json={"general_volunteer_ids": []}, headers=bearer())
    assert changed.json()["general_volunteer_ids"] == []
    assert changed.json()["primary_volunteer_id"] == one


def test_participant_views_and_organiser_only_routes(api):
    event = api.event()
    vendor, headers, _ = api.sign_in(event["id"], "VENDOR")
    assert vendor.get(path(event, "/venue")).status_code == 404  # nothing published
    reserved = element(code="R01", x=10, properties={"stall_class": "RESERVED"})
    save(api, event, layout(element(), reserved, bay()))
    publish(api, event, 1)
    elements = vendor.get(path(event, "/venue")).json()["elements"]
    views = [item.get("vendor_view") for item in elements]
    assert views[0] == {
        "availability": "AVAILABLE",
        "compatible": None,
        "incompatibility_reasons": [],
    }
    assert views[1]["availability"] == "UNAVAILABLE" and views[2] is None
    assert vendor.get(path(event, "/venue/draft")).status_code == 403
    assert vendor.put(path(event, "/venue/draft"), json={}, headers=headers).status_code == 403
    volunteer, _, _ = api.sign_in(event["id"], "VOLUNTEER")
    assert "vendor_view" not in volunteer.get(path(event, "/venue")).text
    assert save(api, event, expected=1, user="bob").status_code == 404


def test_bay_hours_change_without_touching_geometry(api):
    event = api.event()
    save(api, event)
    revision = publish(api, event, 1).json()["planning_revision"]
    url = path(event, f"/loading-bays/{BAY}")
    bad = {"availability_end_at": event["setup_start_at"], "expected_revision": revision}
    assert api.http.patch(url, json=bad, headers=bearer()).status_code == 422
    body = {"availability_start_at": event["load_in_end_at"], "expected_revision": revision}
    assert api.http.patch(url, json=body, headers=bearer()).status_code == 422
    body = {"availability_end_at": event["opening_at"], "expected_revision": 1}
    assert api.http.patch(url, json=body, headers=bearer()).status_code == 409
    body = {
        "availability_start_at": event["setup_start_at"],
        "availability_end_at": event["load_in_end_at"],
        "expected_revision": revision,
    }
    done = api.http.patch(url, json=body, headers=bearer())
    assert done.status_code == 200, done.text
    assert done.json()["planning_revision"] == revision + 1
    venue = api.http.get(path(event, "/venue"), headers=bearer()).json()
    assert venue["elements"][1]["x_m"] == 20 and venue["layout_version"] == 1


def test_geometry_is_frozen_after_allocation(api, db):
    event = api.event()
    save(api, event)
    with db.begin() as connection:
        connection.execute(text("update events set stage = 'ALLOCATION_FINALIZED'"))
    assert save(api, event, expected=1).json()["error"]["code"] == "INVALID_TRANSITION"
    assert publish(api, event, 1).status_code == 409
