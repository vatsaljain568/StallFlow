"""Creates two synthetic demo events through the public API (local only).

    cd backend && uv run python ../frontend/demo_data.py

Needs the API on :8010 and the worker running. Prints one-time invitation links.
"""

import subprocess
import time
import uuid
from datetime import UTC, datetime, timedelta

import httpx

API = "http://localhost:8010/api/v1"
WEB = "http://localhost:5173/app.html#/invite/"

token = (
    subprocess.run(
        ["uv", "run", "python", "-m", "app.cli.dev_token", "--user", "organiser"],
        capture_output=True,
        text=True,
        check=True,
    )
    .stdout.strip()
    .splitlines()[-1]
)
http = httpx.Client(base_url=API, timeout=60, headers={"Authorization": f"Bearer {token}"})


def call(method, path, idem=False, **kw):
    res = http.request(
        method, path, headers={"Idempotency-Key": str(uuid.uuid4())} if idem else {}, **kw
    )
    if res.status_code >= 400:
        raise SystemExit(f"{method} {path} -> {res.status_code} {res.text}")
    return res.json() if res.content else None


now = datetime.now(UTC).replace(second=0, microsecond=0)
at = lambda **kw: (now + timedelta(**kw)).isoformat()  # noqa: E731


def rect(kind, code, x, y, w, h, zone=None, **props):
    return {
        "id": str(uuid.uuid4()),
        "kind": kind,
        "code": code,
        "x_m": x,
        "y_m": y,
        "width_m": w,
        "height_m": h,
        "rotation_deg": 0,
        "zone_id": zone,
        "properties": props,
    }


def stall(code, x, y, zone, water=False, w=4, h=4):
    return rect(
        "STALL",
        code,
        x,
        y,
        w,
        h,
        zone,
        stall_class="STANDARD",
        electricity=True,
        water=water,
        allowed_categories=[],
        min_bid_paise=None,
    )


def create_event(name, location, setup, synthetic=True):
    return call(
        "POST",
        "/events",
        json={
            "name": name,
            "location": location,
            "timezone": "Asia/Kolkata",
            "setup_start_at": at(**setup),
            "load_in_end_at": at(hours=setup["minutes"] / 60 + 5) if "minutes" in setup else None,
            "opening_at": at(hours=6),
            "end_at": at(hours=14),
            "base_fee_paise": 500000,
            "arrival_buffer_min": 5,
            "is_synthetic": synthetic,
        },
    )


def move(event, stage):
    current = call("GET", f"/events/{event['id']}")
    return call(
        "POST",
        f"/events/{event['id']}/transition",
        json={"target_stage": stage, "expected_revision": current["planning_revision"]},
    )


def revision(event):
    return call("GET", f"/events/{event['id']}")["planning_revision"]


def publish_venue(event, elements, width, height):
    draft = call("GET", f"/events/{event['id']}/venue/draft")
    saved = call(
        "PUT",
        f"/events/{event['id']}/venue/draft",
        json={
            "width_m": width,
            "height_m": height,
            "grid_increment_m": 0.5,
            "elements": elements,
            "expected_draft_revision": draft["draft_revision"],
        },
    )
    if not saved["valid"]:
        raise SystemExit(saved["issues"])
    call(
        "POST",
        f"/events/{event['id']}/venue/publish",
        json={
            "expected_draft_revision": saved["draft_revision"],
            "expected_revision": revision(event),
        },
    )


def vendor(event, name, category, size=3, water=False, vehicle="VAN", eta=0, **extra):
    body = {
        "name": name,
        "category": category,
        "contact_name": "Demo contact",
        "required_width_m": size,
        "required_length_m": size,
        "requires_electricity": True,
        "requires_water": water,
        "vehicle_type": vehicle,
        "eta_at": at(minutes=eta),
        "unload_min": 15,
        "setup_min": 25,
        "helpers_required": 1,
        **extra,
    }
    return call("POST", f"/events/{event['id']}/vendors", json=body)


def invite(event, kind, subject):
    body = {"subject_type": kind, "subject_id": subject["id"]}
    return WEB + call("POST", f"/events/{event['id']}/invitations", json=body)["token"]


# ── Event 1: in the middle of setup ──
fair = create_event("Lanternfield Winter Fair", "Old Polo Ground (demo venue)", {"minutes": -20})
eid = fair["id"]
zones = {
    n: call("POST", f"/events/{eid}/zones", json={"name": n})["id"]
    for n in ("Spice lane", "Craft bazaar", "Woollens row", "Lantern court")
}
sp, cr, wo, la = zones.values()

elements = [
    rect(
        "LOADING_BAY",
        f"B0{i + 1}",
        2 + i * 7,
        0,
        6,
        5,
        allowed_vehicle_types=["CAR", "VAN", "SMALL_TRUCK", "HAND_CARRY"],
        active=True,
    )
    for i in range(3)
]
elements += [
    rect("WAITING_AREA", "WAIT", 23, 0, 8, 5),
    rect("EXIT", "GATE-2", 57, 0, 6, 5),
    rect("WALKWAY", "LANE", 2, 5, 61, 3),
    rect("WALKWAY", "CROSS", 2, 22, 61, 4),
    rect("WALKWAY", "SPINE", 29, 8, 6, 14),
    rect("WALKWAY", "SPINE-S", 29, 26, 6, 14),
    rect("ENTRANCE", "MAIN", 29, 40, 6, 4),
    rect("FOOD_COURT", "FOOD", 41, 31, 11, 10),
    rect("OBSTACLE", "TREE", 10, 34, 4, 4),
    rect("VOLUNTEER_HQ", "HQ", 2, 38, 6, 5),
]
elements += [
    stall(f"S{i + 1:02}", 26 if i < 3 else 35, 8 + (i % 3) * 3, sp, water=True, w=3, h=3)
    for i in range(6)
]
elements += [stall(f"S{i + 7:02}", 2 + i * 4, 18, cr) for i in range(6)]
elements += [stall(f"S{i + 13:02}", 2 + i * 4, 26, cr) for i in range(6)]
elements += [stall(f"S{i + 19:02}", 38 + i * 4, 18, wo) for i in range(6)]
elements += [stall(f"S{i + 25:02}", 51 + i * 4, 26, wo) for i in range(3)]
elements += [
    stall("S28", 26, 27, la, w=3, h=3),
    stall("S29", 26, 31, la, w=3, h=3),
    stall("S30", 26, 35, la, w=3, h=3),
    stall("S31", 35, 27, la, w=3, h=3),
    stall("S32", 35, 31, la, w=3, h=3),
]
publish_venue(fair, elements, 64, 44)

volunteers = {}
for name, zone, phone in [
    ("Aarav", cr, None),
    ("Meera", sp, "+91 90000 00001"),
    ("Kabir", sp, None),
    ("Ishita", la, None),
    ("Rohan", wo, "+91 90000 00002"),
    ("Zoya", wo, None),
]:
    volunteers[name] = call(
        "POST",
        f"/events/{eid}/volunteers",
        json={
            "name": name,
            "zone_id": zone,
            "shift_start_at": at(hours=-2),
            "shift_end_at": at(hours=12),
            "contact_phone": phone,
            "share_contact": bool(phone),
        },
    )
for zone, first, second in [
    (sp, "Meera", "Kabir"),
    (cr, "Aarav", "Ishita"),
    (wo, "Rohan", "Zoya"),
    (la, "Ishita", "Aarav"),
]:
    call(
        "PATCH",
        f"/events/{eid}/zones/{zone}",
        json={
            "primary_volunteer_id": volunteers[first]["id"],
            "general_volunteer_ids": [volunteers[second]["id"]],
        },
    )

move(fair, "ONBOARDING")
rows = [
    ("Pahadi Momo Cart", "FOOD", 3, True, "CAR"),
    ("Neel Blue Pottery", "CRAFT", 3, False, "SMALL_TRUCK"),
    ("Kantha Quilt House", "CLOTHING", 3, False, "VAN"),
    ("Valley Pashmina Loom", "CLOTHING", 4, False, "VAN"),
    ("Diya & Brass Works", "DECOR", 3, False, "CAR"),
    ("Jalebi Junction", "FOOD", 3, True, "VAN"),
    ("Paper Kite House", "GAMES", 3, False, "HAND_CARRY"),
    ("Saffron Book Stall", "BOOKS", 4, False, "SMALL_TRUCK"),
    ("Kesar Chai Corner", "FOOD", 3, True, "VAN"),
    ("Toy Train Wooden Toys", "GAMES", 3, False, "VAN"),
    ("Gajak & Rewri Co.", "FOOD", 3, False, "CAR"),
    ("Rangoli Colour Studio", "DECOR", 3, False, "HAND_CARRY"),
    ("Woollen Socks Bazaar", "CLOTHING", 3, False, "VAN"),
    ("Lucknowi Chikan Threads", "CLOTHING", 3, False, "CAR"),
]
vendors = []
for i, (name, category, size, water, vehicle) in enumerate(rows):
    v = vendor(fair, name, category, size, water, vehicle, eta=i * 6)
    call("POST", f"/events/{eid}/vendors/{v['id']}/respond", json={"accepted": True})
    vendors.append(v)

preview = call(
    "POST",
    f"/events/{eid}/allocations/preview",
    json={"expected_revision": revision(fair), "seed": 7},
)
left = [
    {"vendor_id": u["vendor_id"], "reason": "No compatible stall"}
    for u in preview.get("unmatched", [])
]
call(
    "POST",
    f"/events/{eid}/allocations/finalize",
    idem=True,
    json={
        "candidate_id": preview.get("candidate_id") or preview.get("id"),
        "expected_revision": revision(fair),
        "excluded_vendors": left,
    },
)

job = call(
    "POST",
    f"/events/{eid}/schedules/generate",
    json={"expected_revision": revision(fair), "kind": "INITIAL"},
)
job_id = job.get("job_id") or job.get("id")
for _ in range(60):
    job = call("GET", f"/events/{eid}/schedule-jobs/{job_id}")
    if job["status"] not in ("QUEUED", "RUNNING"):
        break
    time.sleep(1)
if job["status"] != "DONE":
    raise SystemExit(f"schedule job {job['status']}: is the worker running?")
plan = call(
    "POST",
    f"/events/{eid}/schedules/{job['proposal_id']}/publish",
    idem=True,
    json={"expected_revision": revision(fair)},
)
move(fair, "SETUP_ACTIVE")

published = call("GET", f"/events/{eid}/schedules/published")["schedule"]
order = sorted(
    (a for a in published["assignments"] if a["unload_start_at"]),
    key=lambda a: a["unload_start_at"],
)
done = 0
for a in order:
    if done == 3:
        break
    base = f"/events/{eid}/vendors/{a['vendor_id']}"
    call("POST", f"{base}/check-in", idem=True, json={})
    res = http.post(
        f"{base}/call",
        headers={"Idempotency-Key": str(uuid.uuid4())},
        json={"schedule_id": published["id"]},
    )
    if res.status_code != 200:
        continue
    operation = {"operation_id": res.json()["operation_id"]}
    call("POST", f"{base}/unloading/start", idem=True, json=operation)
    if done < 2:
        call("POST", f"{base}/unloading/finish", idem=True, json=operation)
    if done == 0:
        call("POST", f"{base}/ready", idem=True, json={})
    done += 1

kesar = vendors[8]
vendor_link = invite(fair, "VENDOR", kesar)
helper_link = invite(fair, "VOLUNTEER", volunteers["Meera"])

# ── Event 2: still onboarding, with premium stalls ──
book = create_event("Old Town Book Fair", "Town Hall courtyard (demo venue)", {"hours": 2})
bid = book["id"]
small = [
    rect(
        "LOADING_BAY",
        "B01",
        0,
        0,
        6,
        4,
        allowed_vehicle_types=["CAR", "VAN", "HAND_CARRY"],
        active=True,
    ),
    rect("WALKWAY", "LANE", 0, 9, 28, 3),
    rect("ENTRANCE", "MAIN", 12, 16, 5, 3),
]
small += [stall(f"S0{i + 1}", 1 + i * 4, 4.5, None) for i in range(4)]
premium = stall("P01", 20, 4.5, None)
premium["properties"].update(stall_class="PREMIUM", min_bid_paise=200000)
publish_venue(book, [*small, premium], 28, 20)
move(book, "ONBOARDING")
for name in ("Deodar Books", "Inkpot Stationery"):
    v = vendor(book, name, "BOOKS", eta=200)
    call("POST", f"/events/{bid}/vendors/{v['id']}/respond", json={"accepted": True})
reader = call(
    "POST", f"/events/{bid}/vendors", json={"name": "Hill Station Readers", "category": "BOOKS"}
)

print("\nDemo data ready. Open each link in its own browser window (each works once):")
print("  Vendor at the venue:", vendor_link)
print("  Volunteer          :", helper_link)
print("  New vendor         :", invite(book, "VENDOR", reader))
