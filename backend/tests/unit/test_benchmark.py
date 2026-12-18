from app.modules.analytics import benchmark
from app.modules.scheduling.validator import validate

SMALL = {"vendors": 12, "bays": 2, "helpers": 4, "cutoff": 240, "opening": 300, "disruption_at": 90}


def test_the_same_seed_makes_the_same_inputs_and_another_seed_does_not():
    first = benchmark.generate(7, "DEFAULT", SMALL)
    assert benchmark.generate(7, "DEFAULT", SMALL) == first
    assert benchmark.generate(8, "DEFAULT", SMALL) != first
    assert len(first["vendors"]) == 12 and len(first["bays"]) == 2 and len(first["volunteers"]) == 4


def test_first_come_first_served_never_breaks_a_hard_rule():
    data = benchmark.generate(3, "DEFAULT", SMALL)
    plan = benchmark.fcfs(data)
    assert validate(data, plan["assignments"]) == []
    placed = [a for a in plan["assignments"] if a["start"] is not None]
    assert placed, "a small scenario should place someone"
    # first come, first served: nobody is started before they arrive
    arrivals = {v["id"]: v["earliest"] for v in data["vendors"]}
    assert all(a["start"] >= arrivals[a["vendor_id"]] for a in placed)


def test_first_come_first_served_leaves_out_a_vendor_no_bay_can_take():
    data = benchmark.generate(3, "DEFAULT", SMALL)
    data["vendors"][0]["vehicle"] = "SPACESHIP"
    result = {a["vendor_id"]: a for a in benchmark.fcfs(data)["assignments"]}
    assert result[data["vendors"][0]["id"]]["reason_codes"] == ["NO_COMPATIBLE_BAY"]


def test_a_run_compares_both_policies_on_identical_inputs_and_repeats():
    first = benchmark.simulate(5, "DEFAULT", time_limit=2.0, params=SMALL)
    second = benchmark.simulate(5, "DEFAULT", time_limit=2.0, params=SMALL)
    assert first == second
    assert first["seed"] == 5 and first["scenario"] == "DEFAULT" and first["ortools_version"]
    for policy in ("FCFS", "CP_SAT"):
        run = first["policies"][policy]
        assert run["initial"]["violations"] == [] and run["after_disruption"]["violations"] == []
        assert run["initial"]["metrics"]["vendors_total"] == 12
        assert {
            "scheduled_count",
            "on_time_count",
            "avg_wait_min",
            "max_wait_min",
            "makespan_min",
            "wait_sample_size",
            "bay_utilisation_pct",
        } <= set(run["after_disruption"]["metrics"])
        assert run["replan_changes"] >= 0
    names = {row["metric"] for row in first["comparison"]}
    assert {
        "scheduled_count",
        "on_time_count",
        "avg_wait_min",
        "makespan_min",
        "replan_changes",
    } <= names
    assert all(row["better"] in ("FCFS", "CP_SAT", "TIE") for row in first["comparison"])


def test_the_replan_keeps_work_that_had_already_started():
    run = benchmark.simulate(5, "DEFAULT", time_limit=2.0, params=SMALL)
    for policy in ("FCFS", "CP_SAT"):
        before = {a["vendor_id"]: a for a in run["policies"][policy]["initial"]["assignments"]}
        after = {
            a["vendor_id"]: a for a in run["policies"][policy]["after_disruption"]["assignments"]
        }
        started = [
            v
            for v, a in before.items()
            if a["start"] is not None and a["start"] < SMALL["disruption_at"]
        ]
        assert all(
            after[v]["start"] == before[v]["start"] and after[v]["bay_id"] == before[v]["bay_id"]
            for v in started
        )


def test_an_unknown_scenario_is_refused():
    try:
        benchmark.generate(1, "NOPE")
    except ValueError as error:
        assert "scenario" in str(error)
    else:
        raise AssertionError("expected a ValueError")
