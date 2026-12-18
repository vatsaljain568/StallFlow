"""Proposals, publication and staleness. Callers hold the event row lock."""

import uuid

from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app.core.errors import ApiError
from app.core.orm import now
from app.modules.events.access import require_revision, require_stage
from app.modules.events.models import Event
from app.modules.notifications.models import Notification
from app.modules.participants.models import Vendor
from app.modules.scheduling.models import ScheduleAssignment, ScheduleHelper, ScheduleVersion
from app.modules.scheduling.snapshot import Clock, as_minutes, build, published_plan, rows
from app.modules.scheduling.validator import violations

PLANNING_STAGES = ("ALLOCATION_FINALIZED", "SETUP_ACTIVE")


def notify(session, event_id, subject_type, subject_id, kind, version_id, message) -> None:
    session.add(
        Notification(
            event_id=event_id,
            subject_type=subject_type,
            subject_id=subject_id,
            kind=kind,
            schedule_version_id=version_id,
            payload={"message": message},
        )
    )


def store(session: Session, event: Event, kind: str, status: str, snapshot, assignments):
    scheduled = [a for a in assignments if a["start"] is not None]
    last = session.scalar(
        select(func.max(ScheduleVersion.number)).where(ScheduleVersion.event_id == event.id)
    )
    version = ScheduleVersion(
        id=uuid.uuid4(),
        event_id=event.id,
        number=(last or 0) + 1,
        base_revision=snapshot["revision"],
        kind=kind,
        solver_status=status,
        input_snapshot=snapshot,
        metrics={
            "scheduled_count": len(scheduled),
            "on_time_count": sum(a["classification"] == "ON_TIME" for a in scheduled),
            "unassigned_count": len(assignments) - len(scheduled),
        },
    )
    session.add(version)
    session.flush()
    clock = Clock(event.setup_start_at)
    for item in assignments:
        row = ScheduleAssignment(
            id=uuid.uuid4(),
            schedule_version_id=version.id,
            event_id=event.id,
            vendor_id=uuid.UUID(item["vendor_id"]),
            layout_version_id=uuid.UUID(snapshot["layout_version_id"]) if item["bay_id"] else None,
            bay_id=uuid.UUID(item["bay_id"]) if item["bay_id"] else None,
            recommended_arrival_at=clock.at(item["arrival"]),
            unload_start_at=clock.at(item["start"]),
            unload_end_at=clock.at(item["end"]),
            estimated_ready_at=clock.at(item["ready"]),
            classification=item["classification"],
            reason_codes=item["reason_codes"],
        )
        session.add(row)
        session.flush()
        for helper in item["volunteer_ids"]:
            session.add(
                ScheduleHelper(
                    assignment_id=row.id, volunteer_id=uuid.UUID(helper), event_id=event.id
                )
            )
    return version


def find(session: Session, event_id, schedule_id) -> ScheduleVersion:
    version = session.get(ScheduleVersion, schedule_id)
    if version is None or version.event_id != event_id:
        raise ApiError(404, "NOT_FOUND", "Schedule not found.")
    return version


def unchanged(old, old_helpers, new, new_helpers) -> bool:
    return (old.bay_id, old.unload_start_at, old.unload_end_at, old_helpers) == (
        new.bay_id,
        new.unload_start_at,
        new.unload_end_at,
        new_helpers,
    )


def publish(session: Session, event: Event, schedule_id, expected_revision: int) -> dict:
    require_stage(event, *PLANNING_STAGES)
    require_revision(event, expected_revision)
    version = find(session, event.id, schedule_id)
    if version.status != "PROPOSED" or version.solver_status not in ("OPTIMAL", "FEASIBLE"):
        raise ApiError(409, "INVALID_TRANSITION", "This proposal cannot be published.")
    if version.base_revision != event.planning_revision:
        raise ApiError(409, "STALE_REVISION", "The event changed; generate a new plan.")
    snapshot = build(session, event)
    clock = Clock(event.setup_start_at)
    new_rows = rows(session, version.id)
    problems = violations(snapshot, [as_minutes(clock, row, h) for row, h in new_rows])
    if problems:
        raise ApiError(
            409,
            "STALE_ASSIGNMENT",
            "The plan no longer fits the event.",
            {"reasons": sorted({code for _, code in problems})},
        )
    previous = {}
    old = published_plan(session, event.id)
    if old:
        previous = {row.vendor_id: (row, h) for row, h in rows(session, old.id)}
        old.status = "SUPERSEDED"
        session.flush()  # free the one-published-plan slot first
    version.status, version.published_at = "PUBLISHED", now()
    for row, helpers in new_rows:
        vendor = session.get(Vendor, row.vendor_id)
        before = previous.get(row.vendor_id)
        if before and unchanged(*before, row, helpers):
            row.acknowledged_at = before[0].acknowledged_at
        if row.unload_start_at is not None:
            if vendor.status == "ALLOCATED":
                vendor.status, vendor.status_updated_at = "SCHEDULED", now()
            message = "Your unloading slot is published."
            for helper in helpers:
                notify(
                    session,
                    event.id,
                    "VOLUNTEER",
                    uuid.UUID(helper),
                    "SCHEDULE_UPDATED",
                    version.id,
                    "Your unloading tasks changed.",
                )
        else:
            if vendor.status == "SCHEDULED":
                vendor.status, vendor.status_updated_at = "ALLOCATED", now()
            message = "You do not have an unloading slot yet."
        notify(session, event.id, "VENDOR", vendor.id, "SCHEDULE_UPDATED", version.id, message)
    event.planning_revision += 1
    return {
        "id": version.id,
        "status": version.status,
        "published_at": version.published_at,
        "planning_revision": event.planning_revision,
    }


def mark_stale(session: Session, event: Event) -> None:
    """After a change, flag published slots that no longer work. Replanning is Task 6."""
    plan = published_plan(session, event.id)
    if not plan:
        return
    session.flush()
    snapshot = build(session, event)
    clock = Clock(event.setup_start_at)
    current = rows(session, plan.id)
    reasons: dict = {}
    for vendor_id, code in violations(snapshot, [as_minutes(clock, r, h) for r, h in current]):
        reasons.setdefault(vendor_id, code)
    for row, _ in current:
        code = reasons.get(str(row.vendor_id))
        if code and code != "MISSING_VENDOR" and row.validity == "VALID":
            row.validity, row.stale_reason = "STALE", code
            notify(
                session,
                event.id,
                "VENDOR",
                row.vendor_id,
                "PLAN_STALE",
                plan.id,
                "Your unloading slot is no longer valid. Wait for a new plan.",
            )


def manual(session: Session, event: Event, expected_revision, base_id, changes) -> ScheduleVersion:
    require_stage(event, *PLANNING_STAGES)
    require_revision(event, expected_revision)
    base = find(session, event.id, base_id)
    snapshot = build(session, event)
    clock = Clock(event.setup_start_at)
    plan = {
        str(row.vendor_id): as_minutes(clock, row, helpers)
        for row, helpers in rows(session, base.id)
    }
    vendors = {v["id"]: v for v in snapshot["vendors"]}
    for change in changes:
        vendor = vendors.get(str(change.vendor_id))
        if vendor is None:
            raise ApiError(422, "VALIDATION_ERROR", "That vendor cannot be scheduled.")
        start = clock.up(change.unload_start_at)
        ready = start + vendor["unload"] + vendor["setup"]
        plan[vendor["id"]] = {
            "vendor_id": vendor["id"],
            "bay_id": str(change.bay_id),
            "volunteer_ids": sorted(str(v) for v in change.volunteer_ids),
            "arrival": max(vendor["earliest"], start - snapshot["buffer"]),
            "start": start,
            "end": start + vendor["unload"],
            "ready": ready,
            "classification": "ON_TIME" if ready <= snapshot["opening"] else "LATE",
            "reason_codes": [],
        }
    assignments = [plan[ident] for ident in vendors if ident in plan]
    problems = violations(snapshot, assignments)
    if problems:
        raise ApiError(
            422,
            "VALIDATION_ERROR",
            "That change breaks the plan.",
            {"reasons": sorted({code for _, code in problems})},
        )
    return store(session, event, "MANUAL", "FEASIBLE", snapshot, assignments)
