"""Compatibility and maximum-cardinality matching. Pure functions: no database or clock."""

import random


def problems(vendor: dict, stall: dict) -> list[str]:
    """Why this vendor cannot use this stall; empty means it can."""
    found = []
    width, length = vendor["width"], vendor["length"]
    fits = (width <= stall["width"] and length <= stall["length"]) or (
        length <= stall["width"] and width <= stall["length"]
    )
    if not fits:
        found.append("TOO_SMALL")
    if vendor["electricity"] and not stall["electricity"]:
        found.append("MISSING_ELECTRICITY")
    if vendor["water"] and not stall["water"]:
        found.append("MISSING_WATER")
    if stall["categories"] and vendor["category"] not in stall["categories"]:
        found.append("CATEGORY_NOT_ALLOWED")
    return found


def match(vendors: dict, stalls: dict, seed: int) -> dict:
    """Largest possible vendor -> stall matching; the seed breaks ties reproducibly."""
    chooser = random.Random(seed)
    vendor_ids, stall_ids = sorted(vendors, key=str), sorted(stalls, key=str)
    chooser.shuffle(vendor_ids)
    chooser.shuffle(stall_ids)
    choices = {v: [s for s in stall_ids if not problems(vendors[v], stalls[s])] for v in vendor_ids}
    taken: dict = {}

    def place(vendor, seen) -> bool:
        for stall in choices[vendor]:
            if stall in seen:
                continue
            seen.add(stall)
            if stall not in taken or place(taken[stall], seen):
                taken[stall] = vendor
                return True
        return False

    for vendor in vendor_ids:
        place(vendor, set())
    return {vendor: stall for stall, vendor in taken.items()}
