from datetime import UTC, datetime
from types import SimpleNamespace

from app.modules.scheduling.snapshot import Clock, waited
from app.modules.scheduling.solver import solve
from app.modules.scheduling.validator import validate


def vendor(ident, eta=0, unload=20, setup=10, helpers=0, vehicle="VAN"):
    return {
        "id": ident,
        "vehicle": vehicle,
        "earliest": eta,
        "unload": unload,
        "setup": setup,
        "helpers": helpers,
    }


def snapshot(vendors, bays=1, helpers=0, cutoff=120, opening=150):
    return {
        "opening": opening,
        "buffer": 5,
        "vendors": vendors,
        "bays": [
            {"id": f"bay{i}", "vehicles": ["VAN"], "start": 0, "end": cutoff, "blocked": []}
            for i in range(bays)
        ],
        "volunteers": [
            {"id": f"h{i}", "start": 0, "end": cutoff, "blocked": []} for i in range(helpers)
        ],
        "previous": {},
    }


def by_vendor(result):
    return {a["vendor_id"]: a for a in result["assignments"]}


def test_one_bay_is_never_double_booked_and_result_repeats():
    data = snapshot([vendor(str(i), eta=0) for i in range(4)])
    result = solve(data)
    assert result["solver_status"] == "OPTIMAL"
    assert validate(data, result["assignments"]) == []
    starts = sorted(a["start"] for a in result["assignments"])
    assert starts == [0, 20, 40, 60]
    assert solve(data) == result


def test_on_time_vendors_come_before_total_count():
    # One long job would block two short ones that can still be ready before opening.
    data = snapshot(
        [vendor("long", unload=60, setup=10), vendor("a", unload=30), vendor("b", unload=30)],
        cutoff=120,
        opening=70,
    )
    result = by_vendor(solve(data))
    assert result["a"]["classification"] == result["b"]["classification"] == "ON_TIME"
    assert result["long"]["classification"] == "LATE"


def test_unschedulable_vendors_are_labelled():
    data = snapshot(
        [
            vendor("truck", vehicle="LARGE_TRUCK"),
            vendor("late", eta=200),
            vendor("needy", helpers=2),
            vendor("ok"),
        ],
        helpers=1,
    )
    result = by_vendor(solve(data))
    assert result["truck"]["reason_codes"] == ["NO_COMPATIBLE_BAY"]
    assert result["late"]["reason_codes"] == ["ETA_AFTER_CUTOFF"]
    assert result["needy"]["reason_codes"] == ["NOT_ENOUGH_HELPERS"]
    assert result["needy"]["start"] is None and result["ok"]["start"] == 0


def test_helpers_are_not_shared_at_the_same_time():
    data = snapshot([vendor("a", helpers=1), vendor("b", helpers=1)], bays=2, helpers=1)
    result = solve(data)
    assert validate(data, result["assignments"]) == []
    first, second = sorted(result["assignments"], key=lambda a: a["start"])
    assert second["start"] >= first["start"] + 20


def test_arrival_is_recommended_with_the_buffer_but_never_before_eta():
    result = by_vendor(solve(snapshot([vendor("a"), vendor("b")])))
    later = max(result.values(), key=lambda a: a["start"])
    assert later["arrival"] == later["start"] - 5
    assert min(a["arrival"] for a in result.values()) == 0


def test_validator_catches_broken_plans():
    data = snapshot([vendor("a", eta=10, helpers=1), vendor("b")], helpers=1)
    good = solve(data)["assignments"]
    clash = [{**a, "start": 10, "end": 30, "bay_id": "bay0"} for a in good]
    assert "BAY_OVERLAP" in validate(data, clash)
    early = [{**a, "start": 0, "end": 20} if a["vendor_id"] == "a" else a for a in good]
    assert "OUTSIDE_WINDOW" in validate(data, early)
    alone = [{**a, "volunteer_ids": []} for a in good]
    assert "HELPER_COUNT" in validate(data, alone)
    assert "MISSING_VENDOR" in validate(data, good[:1])


def test_a_long_job_is_not_left_waiting_behind_a_stream_of_short_ones():
    # Serving every short job on arrival gives the lowest total wait, but starves the long one.
    stream = [vendor(f"s{n:02d}", eta=10 * n, unload=10) for n in range(20)]
    data = snapshot([vendor("long", unload=60), *stream], cutoff=300, opening=400)
    result = by_vendor(solve(data))
    waits = [result[v["id"]]["start"] - v["earliest"] for v in data["vendors"]]
    assert validate(data, list(result.values())) == []
    assert max(waits) <= 60


def test_a_vendor_who_has_already_been_waiting_goes_first():
    # On a replan both can start "now", but one has been at the gate for 100 minutes.
    data = snapshot([vendor("new", unload=20), {**vendor("old", unload=30), "waited": 100}])
    result = by_vendor(solve(data))
    assert result["old"]["start"] == 0 and result["new"]["start"] == 30


def test_only_a_real_check_in_counts_as_time_already_waited():
    clock = Clock(datetime(2026, 12, 24, 0, 0, tzinfo=UTC))
    here = SimpleNamespace(checked_in_at=clock.at(30), eta_at=clock.at(0))
    coming = SimpleNamespace(checked_in_at=None, eta_at=clock.at(0))
    assert waited(clock, here, floor=100) == 70
    assert waited(clock, coming, floor=100) == 0
    assert waited(clock, here, floor=10) == 0
