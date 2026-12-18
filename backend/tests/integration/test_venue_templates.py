import uuid

from tests.conftest import bearer
from tests.integration.test_venue import BAY, STALL, bay, element, layout, path, publish, save

TEMPLATES = "/api/v1/venue-templates"


def zone(api, event):
    reply = api.http.post(path(event, "/zones"), json={"name": "North gate"}, headers=bearer())
    assert reply.status_code == 201, reply.text
    return reply.json()["id"]


def make(api, event, name="Winter hall", user="alice"):
    return api.http.post(
        TEMPLATES, json={"name": name, "source_event_id": event["id"]}, headers=bearer(user)
    )


def apply(api, event, template_id, expected=0, user="alice"):
    return api.http.post(
        path(event, "/venue/apply-template"),
        json={"template_id": template_id, "expected_draft_revision": expected},
        headers=bearer(user),
    )


def source(api, **extra):
    """An event with a saved draft: a stall in a zone, a turned stall and a bay."""
    event = api.event()
    north = zone(api, event)
    document = layout(
        element(id=STALL, zone_id=north),
        element(code="S02", x=10, rotation_deg=30.5),
        element("LOADING_BAY", "B01", 20, 15, 5, 3, id=BAY),
        grid_increment_m=0.5,
        **extra,
    )
    assert save(api, event, document).status_code == 200
    return event


def test_a_layout_is_saved_as_a_template_without_event_specific_ids(api):
    event = source(api)
    made = make(api, event)
    assert made.status_code == 201, made.text
    body = made.json()
    assert body["name"] == "Winter hall" and body["element_count"] == 3
    assert (body["width_m"], body["height_m"]) == (36, 24)
    full = api.http.get(f"{TEMPLATES}/{body['id']}", headers=bearer()).json()
    assert {e["code"] for e in full["elements"]} == {"S01", "S02", "B01"}
    assert all(e.get("zone_id") is None for e in full["elements"])
    assert full["grid_increment_m"] == 0.5
    assert next(e for e in full["elements"] if e["code"] == "S02")["rotation_deg"] == 30.5


def test_a_published_layout_can_be_the_source(api):
    event = api.event()
    assert save(api, event).status_code == 200
    assert publish(api, event, 1).status_code == 200
    assert make(api, event).status_code == 201


def test_templates_are_private_listed_and_deletable(api):
    event = source(api)
    mine = make(api, event).json()
    assert [t["name"] for t in api.http.get(TEMPLATES, headers=bearer()).json()["items"]] == [
        "Winter hall"
    ]
    assert api.http.get(TEMPLATES, headers=bearer("bob")).json()["items"] == []
    assert api.http.get(f"{TEMPLATES}/{mine['id']}", headers=bearer("bob")).status_code == 404
    assert api.http.delete(f"{TEMPLATES}/{mine['id']}", headers=bearer("bob")).status_code == 404
    assert api.http.delete(f"{TEMPLATES}/{mine['id']}", headers=bearer()).status_code == 204
    assert api.http.get(f"{TEMPLATES}/{mine['id']}", headers=bearer()).status_code == 404
    assert api.http.get(TEMPLATES).status_code == 401


def test_creating_a_template_is_checked(api):
    event = source(api)
    assert make(api, event).status_code == 201
    twice = make(api, event)
    assert twice.status_code == 409 and twice.json()["error"]["code"] == "DUPLICATE_NAME"
    assert make(api, event, name="winter HALL").status_code == 409  # ignoring case
    assert make(api, event, name="").status_code == 422
    assert make(api, event, user="bob").status_code == 404  # not their event
    empty = api.event()
    nothing = make(api, empty, name="Empty")
    assert nothing.status_code == 409 and nothing.json()["error"]["code"] == "NO_LAYOUT"
    unknown = api.http.post(
        TEMPLATES, json={"name": "x", "source_event_id": str(uuid.uuid4())}, headers=bearer()
    )
    assert unknown.status_code == 404


def test_each_organiser_may_keep_fifty_templates(api):
    event = source(api)
    for number in range(50):
        assert make(api, event, name=f"T{number}").status_code == 201
    over = make(api, event, name="One too many")
    assert over.status_code == 409 and over.json()["error"]["code"] == "TEMPLATE_LIMIT"


def test_applying_a_template_fills_the_draft_with_fresh_ids(api):
    template = make(api, source(api)).json()
    target = api.event()
    applied = apply(api, target, template["id"])
    assert applied.status_code == 200, applied.text
    body = applied.json()
    assert body["draft_revision"] == 1 and body["valid"] is True
    elements = body["layout"]["elements"]
    assert {e["code"] for e in elements} == {"S01", "S02", "B01"}
    assert STALL not in {e["id"] for e in elements} and BAY not in {e["id"] for e in elements}
    assert all(e["zone_id"] is None for e in elements)
    assert next(e for e in elements if e["code"] == "S02")["rotation_deg"] == 30.5
    assert publish(api, target, 1).status_code == 200  # and it publishes like any layout
    again = apply(api, api.event(), template["id"])
    ids_a = {e["id"] for e in elements}
    ids_b = {e["id"] for e in again.json()["layout"]["elements"]}
    assert not ids_a & ids_b  # every application gets its own ids


def test_applying_replaces_the_draft_and_respects_revisions_and_ownership(api):
    template = make(api, source(api)).json()
    target = api.event()
    one = layout(element(id=STALL, code="OLD"), bay())
    assert save(api, target, one).status_code == 200
    stale = apply(api, target, template["id"], expected=0)
    assert stale.status_code == 409 and stale.json()["error"]["code"] == "STALE_REVISION"
    fresh = apply(api, target, template["id"], expected=1)
    assert fresh.status_code == 200 and fresh.json()["draft_revision"] == 2
    assert "OLD" not in {e["code"] for e in fresh.json()["layout"]["elements"]}
    assert apply(api, api.event(), template["id"], user="bob").status_code == 404
    assert apply(api, api.event(), str(uuid.uuid4())).status_code == 404
    other = api.event(user="bob")
    assert apply(api, other, template["id"], user="bob").status_code == 404  # not bob's template


def test_a_template_cannot_be_applied_once_the_layout_is_frozen(api):
    template = make(api, source(api)).json()
    done = api.event(stage="DRAFT")
    assert apply(api, done, template["id"]).status_code == 200  # drafts accept it
    from tests.integration.test_scheduling import allocated_event

    frozen, _, _ = allocated_event(api)
    refused = apply(api, frozen, template["id"], expected=1)
    assert refused.status_code == 409 and refused.json()["error"]["code"] == "INVALID_TRANSITION"


def test_only_organisers_use_templates(api):
    event = source(api)
    vendor = api.subject(event["id"], "VENDOR")
    from tests.integration.helpers import participant

    client, headers = participant(api, event, "VENDOR", vendor)
    assert client.get(TEMPLATES, headers=headers).status_code == 403
    assert (
        client.post(
            TEMPLATES, json={"name": "x", "source_event_id": event["id"]}, headers=headers
        ).status_code
        == 403
    )
