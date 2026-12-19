import uuid
from datetime import UTC, datetime
from types import SimpleNamespace

from app.modules.scheduling import explain

B1, B2 = uuid.uuid4(), uuid.uuid4()
BAYS = {B1: "B1", B2: "B2"}


def at(hour, minute=0):
    return datetime(2026, 12, 24, hour, minute, tzinfo=UTC)


def row(bay=B1, start=None, validity="VALID", stale=None, reasons=()):
    start = at(4, 30) if start is None and bay else start
    return SimpleNamespace(
        bay_id=bay,
        unload_start_at=start,
        unload_end_at=start,
        validity=validity,
        stale_reason=stale,
        reason_codes=list(reasons),
    )


def change(old, new, old_helpers=(), new_helpers=()):
    return explain.change(old, list(old_helpers), new, list(new_helpers), BAYS, "Asia/Kolkata")


def test_a_move_says_from_where_to_where_and_why():
    old = row(B1, validity="STALE", stale="BAY_CLOSED")
    assert change(old, row(B2, at(5, 10))) == (
        "Moved from Bay B1 at 10:00 am to Bay B2 at 10:40 am because the loading bay is closed."
    )


def test_a_move_nobody_forced_says_it_made_room_for_others():
    assert change(row(B1), row(B1, at(5, 10))) == (
        "Unloading at Bay B1 moved from 10:00 am to 10:40 am to fit other changes."
    )


def test_new_lost_and_helper_only_changes():
    assert change(None, row(B1)) == "Given a slot at Bay B1 at 10:00 am."
    lost = row(None, reasons=["NO_COMPATIBLE_BAY"])
    assert change(row(B1), lost) == "No open loading bay can take this vehicle."
    helpers = change(row(B1), row(B1), old_helpers=["a"], new_helpers=["b"])
    assert helpers == "Helpers changed for the slot at Bay B1 at 10:00 am to fit other changes."
    assert change(row(B1), row(B1)) is None


def test_every_code_has_a_sentence_and_an_unknown_one_is_still_readable():
    assert explain.slot(row(B1)) is None
    stale = row(B1, validity="STALE", stale="SOMETHING_NEW")
    assert explain.slot(stale) == "This slot no longer works because the event plan changed."
    for code in ("NO_COMPATIBLE_BAY", "ETA_AFTER_CUTOFF", "NOT_ENOUGH_HELPERS", "CAPACITY"):
        assert explain.slot(row(None, reasons=[code])).endswith(".")
    assert explain.cause("BAY_CLOSED") == "A loading bay was closed."
    assert explain.cause(None) is None
    assert explain.cause("NEW_THING") == "The event plan changed."
