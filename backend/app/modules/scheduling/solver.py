"""CP-SAT unloading scheduler. A snapshot goes in and a plan comes out: no database or clock.

Times are whole minutes from the event's setup start. Objectives are solved one after another
so a later goal can never make an earlier one worse.
"""

from ortools.sat.python import cp_model


def options(snapshot: dict, vendor: dict) -> tuple[list, list, str | None]:
    """Bays and helpers that could ever serve this vendor, or why none can."""
    bays = [b for b in snapshot["bays"] if vendor["vehicle"] in b["vehicles"]]
    if not bays:
        return [], [], "NO_COMPATIBLE_BAY"
    bays = [b for b in bays if max(vendor["earliest"], b["start"]) + vendor["unload"] <= b["end"]]
    if not bays:
        return [], [], "ETA_AFTER_CUTOFF"
    helpers = [
        h
        for h in snapshot["volunteers"]
        if max(vendor["earliest"], h["start"]) + vendor["unload"] <= h["end"]
    ]
    if len(helpers) < vendor["helpers"]:
        return [], [], "NOT_ENOUGH_HELPERS"
    return bays, helpers if vendor["helpers"] else [], None


def solve(snapshot: dict, time_limit: float = 5.0) -> dict:
    model = cp_model.CpModel()
    horizon = max([b["end"] for b in snapshot["bays"]], default=0)
    bay_busy = {b["id"]: blocked(model, b) for b in snapshot["bays"]}
    helper_busy = {h["id"]: blocked(model, h) for h in snapshot["volunteers"]}
    plans, reasons = {}, {}
    on_time, waiting, changes = [], [], []
    makespan = model.new_int_var(0, horizon + 2880, "makespan")

    for vendor in snapshot["vendors"]:
        ident, unload = vendor["id"], vendor["unload"]
        bays, helpers, reason = options(snapshot, vendor)
        if reason:
            reasons[ident] = reason
            continue
        present = model.new_bool_var(f"present_{ident}")
        start = model.new_int_var(vendor["earliest"], horizon, f"start_{ident}")
        use_bay, use_helper = {}, {}
        for group, chosen, busy in ((bays, use_bay, bay_busy), (helpers, use_helper, helper_busy)):
            for resource in group:
                used = model.new_bool_var(f"{ident}_{resource['id']}")
                chosen[resource["id"]] = used
                busy[resource["id"]].append(
                    model.new_optional_interval_var(
                        start, unload, start + unload, used, f"iv_{ident}_{resource['id']}"
                    )
                )
                model.add(start >= resource["start"]).only_enforce_if(used)
                model.add(start + unload <= resource["end"]).only_enforce_if(used)
        model.add(sum(use_bay.values()) == present)
        model.add(sum(use_helper.values()) == vendor["helpers"] * present)

        ready = unload + vendor["setup"]
        punctual = model.new_bool_var(f"on_time_{ident}")
        model.add_implication(punctual, present)
        model.add(start + ready <= snapshot["opening"]).only_enforce_if(punctual)
        on_time.append(punctual)

        wait = model.new_int_var(0, horizon, f"wait_{ident}")
        model.add(wait == start - vendor["earliest"]).only_enforce_if(present)
        model.add(wait == 0).only_enforce_if(present.negated())
        waiting.append(wait)
        model.add(makespan >= start + ready).only_enforce_if(present)

        before = snapshot["previous"].get(ident)
        if before:
            moved = model.new_bool_var(f"moved_{ident}")
            model.add(start == before["start"]).only_enforce_if(moved.negated())
            if before["bay_id"] in use_bay:
                model.add_implication(moved.negated(), use_bay[before["bay_id"]])
            for helper in before["volunteer_ids"]:
                if helper in use_helper:
                    model.add_implication(moved.negated(), use_helper[helper])
            changes.append(moved)
        plans[ident] = (present, start, use_bay, use_helper)

    for intervals in [*bay_busy.values(), *helper_busy.values()]:
        model.add_no_overlap(intervals)

    stages = [
        (sum(on_time), True),
        (sum(p[0] for p in plans.values()), True),
        (sum(waiting), False),
        (sum(changes), False),
        (makespan, False),
    ]
    status, values = optimise(model, plans, stages, time_limit / len(stages))
    assignments = [
        assignment(snapshot, vendor, values.get(vendor["id"]), reasons.get(vendor["id"]))
        for vendor in snapshot["vendors"]
    ]
    return {"solver_status": status, "assignments": assignments}


def merged(spans: list) -> list:
    """Fixed blocks must not overlap each other or the model would be infeasible."""
    result: list = []
    for start, end in sorted(s for s in spans if s[1] > s[0]):
        if result and start <= result[-1][1]:
            result[-1][1] = max(result[-1][1], end)
        else:
            result.append([start, end])
    return result


def blocked(model, resource: dict) -> list:
    return [
        model.new_interval_var(start, end - start, end, f"block_{resource['id']}_{start}")
        for start, end in merged(resource["blocked"] + resource.get("busy", []))
    ]


def optimise(model, plans, stages, budget: float) -> tuple[str, dict]:
    solver = cp_model.CpSolver()
    solver.parameters.num_workers = 1
    solver.parameters.random_seed = 1
    solver.parameters.max_deterministic_time = budget
    status, values = "OPTIMAL", {}
    for index, (objective, biggest) in enumerate(stages):
        if isinstance(objective, int):  # nothing to optimise, e.g. no previous plan
            if plans:
                continue
        (model.maximize if biggest else model.minimize)(objective)
        result = solver.solve(model)
        if result not in (cp_model.OPTIMAL, cp_model.FEASIBLE):
            if index == 0:
                name = "MODEL_INVALID" if result == cp_model.MODEL_INVALID else "UNKNOWN"
                return name, {}
            return "FEASIBLE", values
        if result != cp_model.OPTIMAL:
            status = "FEASIBLE"
        values = {
            ident: (
                solver.value(start),
                next(bay for bay, used in bays.items() if solver.value(used)),
                sorted(h for h, used in helpers.items() if solver.value(used)),
            )
            for ident, (present, start, bays, helpers) in plans.items()
            if solver.value(present)
        }
        best = round(solver.objective_value)
        model.add(objective >= best if biggest else objective <= best)
        model.clear_hints()
        for present, start, bays, helpers in plans.values():
            for variable in (present, start, *bays.values(), *helpers.values()):
                model.add_hint(variable, solver.value(variable))
    return status, values


def assignment(snapshot, vendor, chosen, reason) -> dict:
    result = {
        "vendor_id": vendor["id"],
        "bay_id": None,
        "volunteer_ids": [],
        "arrival": None,
        "start": None,
        "end": None,
        "ready": None,
        "classification": "UNSCHEDULED",
        "reason_codes": [reason or "CAPACITY"],
    }
    if chosen:
        start, bay_id, helpers = chosen
        result |= timed(snapshot, vendor, start) | {"bay_id": bay_id, "volunteer_ids": helpers}
    return result


def timed(snapshot: dict, vendor: dict, start: int) -> dict:
    ready = start + vendor["unload"] + vendor["setup"]
    return {
        "arrival": max(vendor["earliest"], start - snapshot["buffer"]),
        "start": start,
        "end": start + vendor["unload"],
        "ready": ready,
        "classification": "ON_TIME" if ready <= snapshot["opening"] else "LATE",
        "reason_codes": [],
    }
