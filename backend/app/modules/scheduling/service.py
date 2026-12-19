"""Proposals, publication and staleness. Callers hold the event row lock."""

import os
import uuid
from dataclasses import dataclass, field

from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app.core.errors import ApiError
from app.core.orm import now
from app.modules.events.access import require_revision, require_stage
from app.modules.events.models import Event
from app.modules.notifications.models import Notification
from app.modules.participants.models import Vendor
from app.modules.scheduling import explain
from app.modules.scheduling.models import (
    ScheduleAssignment,
    ScheduleHelper,
    ScheduleVersion,
    SchedulingJob,
)
from app.modules.scheduling.snapshot import Clock, as_minutes, build, published_plan, rows
from app.modules.scheduling.validator import violations
from app.modules.venue.models import LoadingBay
from app.modules.venue.service import layout_row

PLANNING_STAGES = ("ALLOCATION_FINALIZED", "SETUP_ACTIVE")
# A change moves a plan only if a slot slips by more than this many minutes.
SLIP_MIN = int(os.environ.get("REPLAN_SLIP_THRESHOLD_MIN", "10"))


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
    carry_locked_work(session, event, version, snapshot)
    return version


def carry_locked_work(session: Session, event: Event, version, snapshot: dict) -> None:
    """Called, started and finished work stays in the plan exactly as it happened."""
    live = published_plan(session, event.id)
    if not live or not snapshot.get("frozen"):
        return
    for row, helpers in rows(session, live.id):
        if str(row.vendor_id) not in snapshot["frozen"]:
            continue
        copy = ScheduleAssignment(
            id=uuid.uuid4(),
            schedule_version_id=version.id,
            event_id=event.id,
            vendor_id=row.vendor_id,
            layout_version_id=row.layout_version_id,
            bay_id=row.bay_id,
            recommended_arrival_at=row.recommended_arrival_at,
            unload_start_at=row.unload_start_at,
            unload_end_at=row.unload_end_at,
            estimated_ready_at=row.estimated_ready_at,
            classification=row.classification,
            reason_codes=row.reason_codes,
            acknowledged_at=row.acknowledged_at,
        )
        session.add(copy)
        session.flush()
        for helper in helpers:
            session.add(
                ScheduleHelper(
                    assignment_id=copy.id, volunteer_id=uuid.UUID(helper), event_id=event.id
                )
            )


def bay_codes(session: Session, event_id) -> dict:
    """Bay id to printed code for the published venue."""
    layout = layout_row(session, event_id, "PUBLISHED")
    bays = select(LoadingBay).where(LoadingBay.layout_version_id == layout.id)
    return {bay.id: bay.code for bay in session.scalars(bays)}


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


def publish_blockers(session: Session, event: Event, version: ScheduleVersion) -> list[str]:
    """Why a proposal no longer fits what is happening now; empty when it still fits."""
    snapshot = build(session, event)
    clock = Clock(event.setup_start_at)
    placed = [as_minutes(clock, row, helpers) for row, helpers in rows(session, version.id)]
    return sorted({code for _, code in violations(snapshot, placed)})


def publish(session: Session, event: Event, schedule_id, expected_revision: int) -> dict:
    require_stage(event, *PLANNING_STAGES)
    require_revision(event, expected_revision)
    version = find(session, event.id, schedule_id)
    if version.status != "PROPOSED" or version.solver_status not in ("OPTIMAL", "FEASIBLE"):
        raise ApiError(409, "INVALID_TRANSITION", "This proposal cannot be published.")
    if version.base_revision != event.planning_revision:
        raise ApiError(409, "STALE_REVISION", "The event changed; generate a new plan.")
    if problems := publish_blockers(session, event, version):
        raise ApiError(
            409, "STALE_ASSIGNMENT", "The plan no longer fits the event.", {"reasons": problems}
        )
    new_rows = rows(session, version.id)
    locked_vendors = set(build(session, event)["frozen"])
    previous = {}
    old = published_plan(session, event.id)
    if old:
        previous = {row.vendor_id: (row, h) for row, h in rows(session, old.id)}
        old.status = "SUPERSEDED"
        session.flush()  # free the one-published-plan slot first
    version.status, version.published_at = "PUBLISHED", now()
    bays = bay_codes(session, event.id)
    for row, helpers in new_rows:
        if str(row.vendor_id) in locked_vendors:
            continue
        vendor = session.get(Vendor, row.vendor_id)
        before = previous.get(row.vendor_id)
        if before and unchanged(*before, row, helpers):
            row.acknowledged_at = before[0].acknowledged_at
        if row.unload_start_at is not None:
            if vendor.status == "ALLOCATED":
                vendor.status, vendor.status_updated_at = "SCHEDULED", now()
            moved = before and explain.change(*before, row, helpers, bays, event.timezone)
            message = moved or "Your unloading slot is published."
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
            message = f"You do not have an unloading slot yet. {explain.slot(row)}"
        notify(session, event.id, "VENDOR", vendor.id, "SCHEDULE_UPDATED", version.id, message)
    event.planning_revision += 1
    return {
        "id": version.id,
        "status": version.status,
        "published_at": version.published_at,
        "planning_revision": event.planning_revision,
    }


@dataclass
class Outcome:
    material: bool = False
    job_id: uuid.UUID | None = None
    affected: list = field(default_factory=list)


def unscheduled_vendors(snapshot: dict, plan_rows) -> list[str]:
    placed = {
        str(r.vendor_id)
        for r, _ in plan_rows
        if r.unload_start_at is not None and r.validity == "VALID"
    }
    return [v["id"] for v in snapshot["vendors"] if v["id"] not in placed]


def enqueue(session: Session, event: Event, cause: str) -> SchedulingJob:
    """One queued replan per event: an older queued job is dropped for the new one."""
    for old in session.scalars(
        select(SchedulingJob).where(
            SchedulingJob.event_id == event.id, SchedulingJob.status == "QUEUED"
        )
    ):
        old.status = "STALE"
    session.flush()
    job = SchedulingJob(
        id=uuid.uuid4(),
        event_id=event.id,
        target_revision=event.planning_revision,
        trigger="REPLAN",
        cause=cause,
    )
    session.add(job)
    session.flush()
    return job


def changed(session: Session, event: Event, cause: str, capacity: bool = False) -> Outcome:
    """The one place that decides whether a change to live state is material.

    Before a schedule is published every change counts. Afterwards only a change that makes a
    published slot unworkable, slips it past the threshold, turns an on-time slot late or frees
    room for a vendor who has no slot moves the revision and queues a replan.
    """
    plan = published_plan(session, event.id)
    if plan is None or event.stage in ("DRAFT", "ONBOARDING"):
        event.planning_revision += 1
        return Outcome(material=True)
    session.flush()
    snapshot = build(session, event)
    clock = Clock(event.setup_start_at)
    current = rows(session, plan.id)
    reasons: dict = {}
    found = violations(snapshot, [as_minutes(clock, r, h) for r, h in current], SLIP_MIN)
    for vendor_id, code in found:
        reasons.setdefault(vendor_id, code)
    affected = []
    for row, _ in current:
        code = reasons.get(str(row.vendor_id))
        if code and code != "MISSING_VENDOR" and row.validity == "VALID":
            row.validity, row.stale_reason = "STALE", code
            affected.append(str(row.vendor_id))
            notify(
                session,
                event.id,
                "VENDOR",
                row.vendor_id,
                "PLAN_STALE",
                plan.id,
                f"Your unloading slot no longer works because {explain.because(code)}. "
                "Wait for a new plan.",
            )
    material = bool(affected) or (capacity and bool(unscheduled_vendors(snapshot, current)))
    if not material:
        return Outcome()
    event.planning_revision += 1
    job = enqueue(session, event, cause) if event.stage in PLANNING_STAGES else None
    return Outcome(material=True, job_id=job.id if job else None, affected=affected)


def retire_assignment(session: Session, event: Event, vendor_id, reason: str) -> None:
    """A cancelled or absent vendor's slot is no longer theirs. Not a reason to replan."""
    plan = published_plan(session, event.id)
    if not plan:
        return
    for row, _ in rows(session, plan.id):
        if row.vendor_id == vendor_id and row.validity == "VALID":
            row.validity, row.stale_reason = "STALE", reason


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
