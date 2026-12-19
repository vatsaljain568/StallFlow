"""Fixed plain sentences for why a slot is missing, stale or moved. No database, no AI."""

from zoneinfo import ZoneInfo

# Why a published slot stopped working; each reads after "because".
BECAUSE = {
    "BAY_CLOSED": "the loading bay is closed",
    "BAY_OCCUPIED": "the loading bay is still in use",
    "HELPER_OCCUPIED": "a helper is still busy elsewhere",
    "HELPER_UNAVAILABLE": "a helper is not available",
    "HELPER_COUNT": "the number of helpers needed changed",
    "INCOMPATIBLE_BAY": "the bay cannot take this vehicle",
    "OUTSIDE_WINDOW": "the arrival time or bay hours changed",
    "BECAME_LATE": "the stall would no longer be ready before opening",
    "WRONG_DURATION": "the unloading time needed changed",
    "VENDOR_NOT_ELIGIBLE": "the vendor no longer needs unloading",
    "BAY_OVERLAP": "it clashes with another slot",
    "HELPER_OVERLAP": "it clashes with another slot",
    "VENDOR_CANCELLED": "the vendor cancelled",
    "NO_SHOW": "the vendor was marked absent",
}
UNSCHEDULED = {
    "NO_COMPATIBLE_BAY": "No open loading bay can take this vehicle.",
    "ETA_AFTER_CUTOFF": "The vehicle would arrive too late to unload before load-in ends.",
    "NOT_ENOUGH_HELPERS": "There are not enough helpers on shift for this unload.",
    "CAPACITY": "Every suitable bay and helper is already taken.",
}
CAUSES = {
    "VENDOR_ETA": "A vendor changed their arrival time.",
    "VENDOR_CHECKED_IN": "A vendor checked in.",
    "VENDOR_CALLED": "A vendor was called to a bay.",
    "CALL_RETRACTED": "A call to a bay was taken back.",
    "UNLOADING_STARTED": "An unloading started.",
    "UNLOADING_FINISHED": "An unloading finished.",
    "UNLOAD_OVERRUN": "An unloading is running over time.",
    "BAY_CLOSED": "A loading bay was closed.",
    "BAY_REOPENED": "A loading bay was reopened.",
    "BAY_HOURS_CHANGED": "A loading bay's hours changed.",
    "DEADLINE_CHANGED": "The load-in deadline changed.",
    "REQUIREMENT_CORRECTION": "A vendor's requirements were corrected.",
    "VOLUNTEER_ADDED": "A helper joined.",
    "VOLUNTEER_CHANGED": "A helper's shift changed.",
    "VOLUNTEER_AVAILABILITY": "A helper's availability changed.",
}
CHANGED = "the event plan changed"


def cause(code: str | None) -> str | None:
    return None if code is None else CAUSES.get(code, "The event plan changed.")


def because(code: str | None) -> str:
    return BECAUSE.get(code, CHANGED)


def slot(row) -> str | None:
    """Why this slot is empty or no longer usable; nothing to say about a healthy one."""
    if row.validity == "STALE":
        return f"This slot no longer works because {because(row.stale_reason)}."
    if row.unload_start_at is None:
        code = next(iter(row.reason_codes), "CAPACITY")
        return UNSCHEDULED.get(code, UNSCHEDULED["CAPACITY"])
    return None


def change(old, old_helpers, new, new_helpers, bays: dict, zone: str) -> str | None:
    """One sentence on how a vendor's slot differs from the live one, or None if it does not."""

    def time(moment):
        local = moment.astimezone(ZoneInfo(zone))
        return local.strftime("%I:%M %p").lstrip("0").lower()

    def place(row):
        return f"Bay {bays.get(row.bay_id, '?')} at {time(row.unload_start_at)}"

    if new.unload_start_at is None:
        return None if old is None or old.unload_start_at is None else slot(new)
    if old is None or old.unload_start_at is None:
        return f"Given a slot at {place(new)}."
    why = (
        f"because {because(old.stale_reason)}"
        if old.validity == "STALE"
        else "to fit other changes"
    )
    if old.bay_id != new.bay_id:
        return f"Moved from {place(old)} to {place(new)} {why}."
    if (old.unload_start_at, old.unload_end_at) != (new.unload_start_at, new.unload_end_at):
        return (
            f"Unloading at Bay {bays.get(new.bay_id, '?')} moved from "
            f"{time(old.unload_start_at)} to {time(new.unload_start_at)} {why}."
        )
    if old_helpers != new_helpers:
        return f"Helpers changed for the slot at {place(new)} {why}."
    return None
