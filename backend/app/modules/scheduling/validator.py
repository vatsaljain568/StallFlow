"""Checks a plan against a snapshot without trusting the solver that made it."""

from itertools import combinations


def clashes(start, end, other_start, other_end) -> bool:
    return start < other_end and other_start < end


def overlap(start, end, other_start, other_end) -> int:
    return min(end, other_end) - max(start, other_start)


def violations(snapshot: dict, assignments: list[dict], slip: int = 0) -> list[tuple[str, str]]:
    """Problems with a plan. A small slip is tolerated only for facts that moved after planning:
    a late arrival or a bay or helper still held by earlier work."""
    vendors = {v["id"]: v for v in snapshot["vendors"]}
    bays = {b["id"]: b for b in snapshot["bays"]}
    helpers = {h["id"]: h for h in snapshot["volunteers"]}
    frozen = set(snapshot.get("frozen", []))
    found, placed, seen = [], [], set()
    for item in assignments:
        ident = item["vendor_id"]
        if ident in frozen:
            continue
        vendor = vendors.get(ident)
        if ident in seen:
            found.append((ident, "DUPLICATE_VENDOR"))
        seen.add(ident)
        if item["start"] is None:
            continue
        if vendor is None:
            found.append((ident, "VENDOR_NOT_ELIGIBLE"))
            continue
        start, end = item["start"], item["end"]
        placed.append(item)
        if end - start != vendor["unload"]:
            found.append((ident, "WRONG_DURATION"))
        bay = bays.get(item["bay_id"])
        if bay is None or vendor["vehicle"] not in bay["vehicles"]:
            found.append((ident, "INCOMPATIBLE_BAY"))
        late_by = vendor["earliest"] - start
        if late_by > slip or (bay and (start < bay["start"] or end > bay["end"])):
            found.append((ident, "OUTSIDE_WINDOW"))
        chosen = item["volunteer_ids"]
        if len(set(chosen)) != vendor["helpers"] or len(chosen) != vendor["helpers"]:
            found.append((ident, "HELPER_COUNT"))
        for helper_id in chosen:
            helper = helpers.get(helper_id)
            if helper is None or start < helper["start"] or end > helper["end"]:
                found.append((ident, "HELPER_UNAVAILABLE"))
            elif any(clashes(start, end, *block) for block in helper["blocked"]):
                found.append((ident, "HELPER_UNAVAILABLE"))
        if bay and any(clashes(start, end, *block) for block in bay["blocked"]):
            found.append((ident, "BAY_CLOSED"))
        if bay and any(overlap(start, end, *b) > slip for b in bay.get("busy", [])):
            found.append((ident, "BAY_OCCUPIED"))
        for helper_id in chosen:
            held = helpers.get(helper_id, {}).get("busy", [])
            if any(overlap(start, end, *b) > slip for b in held):
                found.append((ident, "HELPER_OCCUPIED"))
        if item["classification"] == "ON_TIME" and end + vendor["setup"] > snapshot["opening"]:
            found.append((ident, "BECAME_LATE"))
    for first, second in combinations(placed, 2):
        if not clashes(first["start"], first["end"], second["start"], second["end"]):
            continue
        for code, shared in (
            ("BAY_OVERLAP", first["bay_id"] == second["bay_id"]),
            ("HELPER_OVERLAP", set(first["volunteer_ids"]) & set(second["volunteer_ids"])),
        ):
            if shared:
                found += [(first["vendor_id"], code), (second["vendor_id"], code)]
    found += [(ident, "MISSING_VENDOR") for ident in vendors.keys() - seen]
    return found


def validate(snapshot: dict, assignments: list[dict]) -> list[str]:
    return sorted({code for _, code in violations(snapshot, assignments)})
