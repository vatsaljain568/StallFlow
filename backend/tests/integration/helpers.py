import uuid
from datetime import datetime, timedelta

from tests.conftest import ORIGIN, bearer

STALL_A = "00000000-0000-4000-8000-00000000000a"
STALL_B = "00000000-0000-4000-8000-00000000000b"
STALL_R = "00000000-0000-4000-8000-00000000000c"
BAY = "00000000-0000-4000-8000-0000000000b1"


def url(event, tail=""):
    return f"/api/v1/events/{event['id']}{tail}"


def current(api, event):
    return api.http.get(url(event), headers=bearer()).json()


def stall(ident, code, x, size=3, **properties):
    return {
        "id": ident,
        "kind": "STALL",
        "code": code,
        "x_m": x,
        "y_m": 2,
        "width_m": size,
        "height_m": size,
        "properties": properties,
    }


def publish_venue(api, event, stalls=None):
    """Small stall A (electricity), large stall B (water), one reserved, one van bay."""
    stalls = (
        stalls
        if stalls is not None
        else [
            stall(STALL_A, "A", 2, electricity=True),
            stall(STALL_B, "B", 10, size=5, water=True),
            stall(STALL_R, "R", 20, stall_class="RESERVED", electricity=True),
        ]
    )
    bay = {
        "id": BAY,
        "kind": "LOADING_BAY",
        "code": "B1",
        "x_m": 2,
        "y_m": 15,
        "width_m": 5,
        "height_m": 3,
        "properties": {"allowed_vehicle_types": ["VAN"]},
    }
    document = {"width_m": 36, "height_m": 24, "elements": [*stalls, bay]}
    saved = api.http.put(
        url(event, "/venue/draft"),
        json={**document, "expected_draft_revision": 0},
        headers=bearer(),
    )
    assert saved.status_code == 200, saved.text
    done = api.http.post(
        url(event, "/venue/publish"),
        json={
            "expected_draft_revision": 1,
            "expected_revision": current(api, event)["planning_revision"],
        },
        headers=bearer(),
    )
    assert done.status_code == 200, done.text


def requirements(event, **extra):
    start = datetime.fromisoformat(event["setup_start_at"].replace("Z", "+00:00"))
    return {
        "required_width_m": 3,
        "required_length_m": 3,
        "requires_electricity": False,
        "requires_water": False,
        "vehicle_type": "VAN",
        "eta_at": (start + timedelta(minutes=10)).isoformat(),
        "unload_min": 20,
        "setup_min": 30,
        "helpers_required": 0,
        **extra,
    }


def add_vendor(api, event, name="Candles", confirmed=True, **extra):
    body = {"name": name, "category": "CRAFT", **requirements(event), **extra}
    response = api.http.post(url(event, "/vendors"), json=body, headers=bearer())
    assert response.status_code == 201, response.text
    vendor = response.json()
    if confirmed:
        response = api.http.post(
            url(event, f"/vendors/{vendor['id']}/respond"),
            json={"accepted": True},
            headers=bearer(),
        )
        assert response.status_code == 200, response.text
    return vendor["id"]


def add_volunteer(api, event, name="Helper", **extra):
    body = {
        "name": name,
        "shift_start_at": event["setup_start_at"],
        "shift_end_at": event["end_at"],
        **extra,
    }
    response = api.http.post(url(event, "/volunteers"), json=body, headers=bearer())
    assert response.status_code == 201, response.text
    return response.json()["id"]


def preview(api, event, **body):
    body.setdefault("expected_revision", current(api, event)["planning_revision"])
    return api.http.post(url(event, "/allocations/preview"), json=body, headers=bearer())


def finalize(api, event, candidate, excluded=(), key=None, revision=None):
    return api.http.post(
        url(event, "/allocations/finalize"),
        json={
            "candidate_id": candidate["candidate_id"],
            "expected_revision": revision or candidate["base_revision"],
            "excluded_vendors": [{"vendor_id": v, "reason": "No space"} for v in excluded],
        },
        headers={**bearer(), "Idempotency-Key": key or str(uuid.uuid4())},
    )


def participant(api, event, kind, subject_id):
    client, headers, _ = api.sign_in(event["id"], kind, subject_id)
    headers["Origin"] = ORIGIN
    return client, headers
