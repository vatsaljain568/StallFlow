"""Reproducible FCFS vs CP-SAT comparison on seeded synthetic data. No database and no clock.

Both policies get the same vendors, bays, helpers and the same bay closure, and both plans are
checked by the same validator, so neither can win by breaking a hard rule. All times are whole
minutes. Every vendor's arrival time is treated as known at the start; a real day would learn
some of them later, so this flatters both policies equally.
"""

import hashlib
import json
import random
from importlib.metadata import version

from app.modules.scheduling.solver import fcfs, solve
from app.modules.scheduling.validator import validate

SCENARIOS = {
    "DEFAULT": {
        "vendors": 60,
        "bays": 3,
        "helpers": 8,
        "cutoff": 480,
        "opening": 540,
        "buffer": 5,
        "disruption_at": 180,
        "closure_min": 90,
    }
}
VEHICLES = ["HAND_CARRY"] * 2 + ["VAN"] * 5 + ["TRUCK"] * 3
BAY_VEHICLES = [["HAND_CARRY", "VAN"], ["HAND_CARRY", "VAN", "TRUCK"], ["VAN", "TRUCK"]]


def settings_for(scenario: str, params: dict | None) -> dict:
    if scenario not in SCENARIOS:
        raise ValueError(f"Unknown scenario: {scenario}")
    return {**SCENARIOS[scenario], **(params or {})}


def generate(seed: int, scenario: str = "DEFAULT", params: dict | None = None) -> dict:
    cfg = settings_for(scenario, params)
    rng = random.Random(seed)
    vendors = [
        {
            "id": f"v{n:03d}",
            "vehicle": rng.choice(VEHICLES),
            "earliest": rng.randint(0, cfg["cutoff"] * 5 // 8),
            "unload": rng.randint(10, 40),
            "setup": rng.randint(20, 60),
            "helpers": rng.choice([0, 0, 1, 1, 2]),
        }
        for n in range(cfg["vendors"])
    ]
    bays = [
        {
            "id": f"b{n}",
            "vehicles": BAY_VEHICLES[n % len(BAY_VEHICLES)],
            "start": 0,
            "end": cfg["cutoff"],
            "blocked": [],
            "busy": [],
        }
        for n in range(cfg["bays"])
    ]
    volunteers = [
        {
            "id": f"h{n}",
            "start": 0 if n % 4 else cfg["cutoff"] // 8,
            "end": cfg["cutoff"],
            "blocked": [],
            "busy": [],
        }
        for n in range(cfg["helpers"])
    ]
    return {
        "opening": cfg["opening"],
        "buffer": cfg["buffer"],
        "vendors": vendors,
        "bays": bays,
        "volunteers": volunteers,
        "previous": {},
        "frozen": [],
    }


def metrics(snapshot: dict, assignments: list[dict]) -> dict:
    vendors = {v["id"]: v for v in snapshot["vendors"]}
    placed = [a for a in assignments if a["start"] is not None]
    waits = [a["start"] - vendors[a["vendor_id"]]["earliest"] for a in placed]
    on_time = sum(1 for a in placed if a["classification"] == "ON_TIME")
    bay_minutes = sum(b["end"] - b["start"] for b in snapshot["bays"])
    helper_minutes = sum(h["end"] - h["start"] for h in snapshot["volunteers"])
    bay_busy = sum(a["end"] - a["start"] for a in placed)
    helper_busy = sum((a["end"] - a["start"]) * len(a["volunteer_ids"]) for a in placed)

    def pct(part, whole):
        return round(100 * part / whole, 2) if whole else 0.0

    return {
        "vendors_total": len(assignments),
        "scheduled_count": len(placed),
        "unscheduled_count": len(assignments) - len(placed),
        "on_time_count": on_time,
        "late_count": len(placed) - on_time,
        "on_time_pct_of_scheduled": pct(on_time, len(placed)),
        "avg_wait_min": round(sum(waits) / len(waits), 2) if waits else 0.0,
        "max_wait_min": max(waits, default=0),
        "wait_sample_size": len(waits),
        "makespan_min": max((a["ready"] for a in placed), default=0),
        "bay_utilisation_pct": pct(bay_busy, bay_minutes),
        "helper_utilisation_pct": pct(helper_busy, helper_minutes),
    }


def after_closure(snapshot: dict, initial: list[dict], cfg: dict) -> tuple[dict, list[dict]]:
    """The snapshot a replan would see once the first bay closes, and the work already begun."""
    cut = cfg["disruption_at"]
    begun = [a for a in initial if a["start"] is not None and a["start"] < cut]
    done = {a["vendor_id"] for a in begun}
    bays = [{**b, "blocked": list(b["blocked"]), "busy": list(b["busy"])} for b in snapshot["bays"]]
    helpers = [{**h, "busy": list(h["busy"])} for h in snapshot["volunteers"]]
    bays[0]["blocked"].append([cut, cut + cfg["closure_min"]])
    by_id = {r["id"]: r for r in (*bays, *helpers)}
    for item in begun:
        if item["end"] > cut:
            for ident in (item["bay_id"], *item["volunteer_ids"]):
                by_id[ident]["busy"].append([item["start"], item["end"]])
    remaining = [
        {**v, "earliest": max(v["earliest"], cut), "waited": max(0, cut - v["earliest"])}
        for v in snapshot["vendors"]
        if v["id"] not in done
    ]
    previous = {
        a["vendor_id"]: a for a in initial if a["start"] is not None and a["vendor_id"] not in done
    }
    changed = {
        **snapshot,
        "vendors": remaining,
        "bays": bays,
        "volunteers": helpers,
        "previous": previous,
    }
    return changed, begun


def same_slot(old: dict, new: dict) -> bool:
    keys = ("start", "bay_id", "volunteer_ids")
    return all(old[k] == new[k] for k in keys)


def run_policy(snapshot, cfg, plan_for) -> dict:
    first = plan_for(snapshot)
    initial = first["assignments"]
    later, begun = after_closure(snapshot, initial, cfg)
    second = plan_for(later)
    new = {a["vendor_id"]: a for a in second["assignments"]}
    old = {a["vendor_id"]: a for a in initial}
    changes = sum(
        1
        for v, a in old.items()
        if v in new and a["start"] is not None and not same_slot(a, new[v])
    )
    final = [*begun, *second["assignments"]]
    order = {v["id"]: n for n, v in enumerate(snapshot["vendors"])}
    final.sort(key=lambda a: order[a["vendor_id"]])
    return {
        "initial": {
            "solver_status": first["solver_status"],
            "violations": validate(snapshot, initial),
            "metrics": metrics(snapshot, initial),
            "assignments": initial,
        },
        "after_disruption": {
            "solver_status": second["solver_status"],
            "violations": validate(later, second["assignments"]),
            "metrics": metrics(snapshot, final),
            "assignments": final,
        },
        "replan_changes": changes,
    }


LOWER_IS_BETTER = {
    "avg_wait_min",
    "max_wait_min",
    "makespan_min",
    "replan_changes",
    "unscheduled_count",
    "late_count",
}
COMPARED = (
    "scheduled_count",
    "on_time_count",
    "on_time_pct_of_scheduled",
    "late_count",
    "avg_wait_min",
    "max_wait_min",
    "makespan_min",
    "bay_utilisation_pct",
)


def compare(policies: dict) -> list[dict]:
    rows = []
    for name in COMPARED:
        rows.append(
            row(
                name,
                *(policies[p]["after_disruption"]["metrics"][name] for p in ("FCFS", "CP_SAT")),
            )
        )
    rows.append(
        row(
            "replan_changes",
            policies["FCFS"]["replan_changes"],
            policies["CP_SAT"]["replan_changes"],
        )
    )
    return rows


def row(name: str, fcfs_value, solver_value) -> dict:
    lower = name in LOWER_IS_BETTER
    if fcfs_value == solver_value:
        better = "TIE"
    elif (fcfs_value < solver_value) == lower:
        better = "FCFS"
    else:
        better = "CP_SAT"
    return {
        "metric": name,
        "fcfs": fcfs_value,
        "cp_sat": solver_value,
        "better": better,
        "lower_is_better": lower,
    }


def simulate(
    seed: int, scenario: str = "DEFAULT", time_limit: float = 5.0, params: dict | None = None
) -> dict:
    cfg = settings_for(scenario, params)
    snapshot = generate(seed, scenario, params)
    digest = hashlib.sha256(json.dumps(snapshot, sort_keys=True).encode()).hexdigest()
    policies = {
        "FCFS": run_policy(snapshot, cfg, fcfs),
        "CP_SAT": run_policy(snapshot, cfg, lambda s: solve(s, time_limit)),
    }
    return {
        "seed": seed,
        "scenario": scenario,
        "parameters": cfg,
        "solver_time_limit_s": time_limit,
        "ortools_version": version("ortools"),
        "inputs_sha256": digest,
        "policies": policies,
        "comparison": compare(policies),
        "notes": [
            "Both policies see identical vendors, bays, helpers and the same bay closure.",
            "Plans are checked by the same validator; a plan with a violation would be listed.",
            "Arrival times are known up front for both policies.",
            "CP_SAT status FEASIBLE means the time budget ended before optimality was proved.",
        ],
    }
