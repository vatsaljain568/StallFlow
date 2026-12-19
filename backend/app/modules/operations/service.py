"""Actual work on the day: calls, starts, finishes and the disruptions around them.

Every function here runs inside the event row lock taken by its router, so the checks and the
writes cannot interleave with another request. Partial unique indexes are the last guard.
"""

import uuid
from datetime import datetime, timedelta

from pydantic import ValidationError
from sqlalchemy import select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from app.core.errors import ApiError
from app.core.orm import audit, now
from app.modules.allocation import matching
from app.modules.allocation.service import active_allocations, facts, needs
from app.modules.events.access import not_found, require_revision, require_stage
from app.modules.events.models import Event
from app.modules.events.schemas import check_order
from app.modules.notifications.models import Notification
from app.modules.operations.models import (
    ActiveHelperAssignment,
    Disruption,
    UnloadingOperation,
    VendorReport,
)
from app.modules.operations.schemas import (
    ClosureDetails,
    DeadlineDetails,
    OverrunDetails,
    RequirementDetails,
)
from app.modules.participants.models import Unavailability, Vendor, Volunteer
from app.modules.scheduling.service import SLIP_MIN, Outcome, changed
from app.modules.scheduling.snapshot import published_plan, rows
from app.modules.venue.models import LoadingBay, Stall

LIVE = ("SETUP_ACTIVE", "OPEN")
ACTIVE_STATES = ("CALLED", "IN_PROGRESS")
LOCKED_FOR_UNLOAD_FIELDS = ("CALLED", "UNLOADING", "SETTING_UP", "READY")


def refuse(vendor: Vendor, action: str) -> ApiError:
    return ApiError(409, "INVALID_TRANSITION", f"A {vendor.status} vendor cannot {action}.")


def set_status(vendor: Vendor, status: str) -> None:
    vendor.status, vendor.status_updated_at = status, now()


def operation_for(session: Session, event: Event, vendor: Vendor, operation_id):
    op = session.get(UnloadingOperation, operation_id)
    if op is None or op.event_id != event.id or op.vendor_id != vendor.id:
        raise not_found()
    return op


def active_operation(session: Session, vendor: Vendor) -> UnloadingOperation | None:
    return session.scalar(
        select(UnloadingOperation).where(
            UnloadingOperation.vendor_id == vendor.id,
            UnloadingOperation.state.in_(ACTIVE_STATES),
        )
    )


def helper_rows(session: Session, op: UnloadingOperation) -> list[ActiveHelperAssignment]:
    return list(
        session.scalars(
            select(ActiveHelperAssignment)
            .where(ActiveHelperAssignment.operation_id == op.id)
            .order_by(ActiveHelperAssignment.volunteer_id)
        )
    )


def operation_view(session: Session, op: UnloadingOperation) -> dict:
    return {
        "operation_id": op.id,
        "vendor_id": op.vendor_id,
        "bay_id": op.bay_id,
        "volunteer_ids": [h.volunteer_id for h in helper_rows(session, op)],
        "state": op.state,
        "called_at": op.called_at,
        "actual_start_at": op.actual_start_at,
        "actual_end_at": op.actual_end_at,
        "expected_end_at": op.expected_end_at,
    }


def release_helpers(session: Session, op: UnloadingOperation) -> None:
    for helper in helper_rows(session, op):
        helper.state, helper.released_at = "RELEASED", now()


def closure_now(session: Session, resource_id, start: datetime, end: datetime):
    return session.scalar(
        select(Unavailability)
        .where(
            Unavailability.resource_id == resource_id,
            Unavailability.cleared_at.is_(None),
            Unavailability.start_at < end,
            (Unavailability.end_at.is_(None)) | (Unavailability.end_at > start),
        )
        .limit(1)
    )


def helper_unavailable(session: Session, volunteer: Volunteer, start, end) -> bool:
    on_shift = (
        volunteer.active
        and volunteer.shift_start_at
        and volunteer.shift_end_at
        and volunteer.shift_start_at <= start
        and end <= volunteer.shift_end_at
    )
    return not on_shift or closure_now(session, volunteer.id, start, end) is not None


def is_unassigned(session: Session, event: Event, vendor: Vendor) -> bool:
    plan = published_plan(session, event.id)
    if plan is None:
        return True
    return not any(
        r.vendor_id == vendor.id and r.unload_start_at is not None
        for r, _ in rows(session, plan.id)
    )


# --- arrival -------------------------------------------------------------------------------


def set_eta(session: Session, event: Event, vendor: Vendor, eta_at, principal, reason) -> Outcome:
    require_stage(event, "ALLOCATION_FINALIZED", "SETUP_ACTIVE")
    if vendor.status not in ("ALLOCATED", "SCHEDULED"):
        raise refuse(vendor, "change its arrival time")
    old, vendor.eta_at = vendor.eta_at, eta_at
    session.flush()
    outcome = changed(session, event, "VENDOR_ETA", capacity=False)
    audit(session, principal, event.id, "vendor.eta", vendor.id, old=str(old), reason=reason)
    return outcome


def check_in(session: Session, event: Event, vendor: Vendor, principal, notes) -> None:
    require_stage(event, "ALLOCATION_FINALIZED", "SETUP_ACTIVE")
    if vendor.status == "WAITING":
        return
    if vendor.status not in ("ALLOCATED", "SCHEDULED"):
        raise refuse(vendor, "check in")
    unassigned = is_unassigned(session, event, vendor)
    vendor.checked_in_at = now()
    set_status(vendor, "WAITING")
    session.flush()
    changed(session, event, "VENDOR_CHECKED_IN", capacity=unassigned)
    audit(session, principal, event.id, "vendor.checked_in", vendor.id, notes=bool(notes))


# --- calling, unloading, finishing ---------------------------------------------------------


def call(session: Session, event: Event, vendor: Vendor, schedule_id, principal) -> dict:
    require_stage(event, "SETUP_ACTIVE")
    existing = active_operation(session, vendor)
    if existing and existing.state == "CALLED" and existing.schedule_version_id == schedule_id:
        return operation_view(session, existing)
    if vendor.status != "WAITING":
        raise refuse(vendor, "be called")
    plan = published_plan(session, event.id)
    mine = None
    if plan and plan.id == schedule_id:
        mine = next(((r, h) for r, h in rows(session, plan.id) if r.vendor_id == vendor.id), None)
    if mine is None or mine[0].bay_id is None or mine[0].validity != "VALID":
        raise ApiError(409, "STALE_ASSIGNMENT", "This vendor has no current slot to call.")
    assignment, helper_ids = mine
    moment = now()
    end = moment + timedelta(minutes=vendor.unload_min)
    if end > event.load_in_end_at:
        raise ApiError(409, "CUT_OFF_PASSED", "Unloading would finish after the load-in cutoff.")
    bay = session.get(LoadingBay, (assignment.layout_version_id, assignment.bay_id))
    window_start = bay.availability_start_at or event.setup_start_at
    window_end = bay.availability_end_at or event.load_in_end_at
    if not bay.active or moment < window_start or end > window_end:
        raise ApiError(409, "STALE_ASSIGNMENT", "The bay is not open for this unloading.")
    if closure_now(session, bay.id, moment, end):
        raise ApiError(409, "STALE_ASSIGNMENT", "The bay is closed.")
    if session.scalar(
        select(UnloadingOperation.id).where(
            UnloadingOperation.layout_version_id == bay.layout_version_id,
            UnloadingOperation.bay_id == bay.id,
            UnloadingOperation.state.in_(ACTIVE_STATES),
        )
    ):
        raise ApiError(409, "RESOURCE_OCCUPIED", "The bay is in use.")
    helpers = [session.get(Volunteer, uuid.UUID(h)) for h in helper_ids]
    for helper in helpers:
        if session.scalar(
            select(ActiveHelperAssignment.id).where(
                ActiveHelperAssignment.volunteer_id == helper.id,
                ActiveHelperAssignment.state != "RELEASED",
            )
        ):
            raise ApiError(409, "RESOURCE_OCCUPIED", "A planned helper is busy.")
        if helper_unavailable(session, helper, moment, end):
            raise ApiError(409, "STALE_ASSIGNMENT", "A planned helper is not available.")
    if moment < assignment.unload_start_at:
        reserve_check(session, plan, vendor, assignment, helper_ids, moment, end)
    op = UnloadingOperation(
        id=uuid.uuid4(),
        event_id=event.id,
        vendor_id=vendor.id,
        layout_version_id=bay.layout_version_id,
        bay_id=bay.id,
        schedule_version_id=plan.id,
        called_at=moment,
        expected_end_at=end,
    )
    try:
        with session.begin_nested():
            session.add(op)
            session.flush()
            for helper in helpers:
                session.add(
                    ActiveHelperAssignment(
                        id=uuid.uuid4(),
                        event_id=event.id,
                        volunteer_id=helper.id,
                        operation_id=op.id,
                    )
                )
            session.flush()
    except IntegrityError as error:
        raise ApiError(409, "RESOURCE_OCCUPIED", "The bay or a helper was just taken.") from error
    set_status(vendor, "CALLED")
    session.flush()
    changed(session, event, "VENDOR_CALLED")
    session.add(
        Notification(
            event_id=event.id,
            subject_type="VENDOR",
            subject_id=vendor.id,
            kind="CALLED",
            payload={"message": f"You are called. Drive to bay {bay.code} now."},
        )
    )
    audit(session, principal, event.id, "vendor.called", vendor.id, operation_id=str(op.id))
    return operation_view(session, op)


def reserve_check(session, plan, vendor, assignment, helper_ids, moment, end) -> None:
    """An early call may not push another valid slot back by more than the slip threshold."""
    for other, helpers in rows(session, plan.id):
        if other.vendor_id == vendor.id or other.unload_start_at is None:
            continue
        if other.validity != "VALID" or other.unload_end_at <= moment:
            continue
        if session.get(Vendor, other.vendor_id).status not in ("ALLOCATED", "SCHEDULED", "WAITING"):
            continue  # already called, started or finished: its slot no longer reserves anything
        shares = other.bay_id == assignment.bay_id or set(helpers) & set(helper_ids)
        pushed = min(end, other.unload_end_at) - max(moment, other.unload_start_at)
        if shares and pushed > timedelta(minutes=SLIP_MIN):
            raise ApiError(409, "RESOURCE_RESERVED", "That bay or helper is reserved for others.")


def retract(session: Session, event: Event, vendor: Vendor, reason: str, principal) -> None:
    require_stage(event, *LIVE)
    op = active_operation(session, vendor)
    if op is None or op.state != "CALLED":
        raise refuse(vendor, "have its call retracted")
    op.state, op.retracted_at, op.retract_reason = "RETRACTED", now(), reason
    release_helpers(session, op)
    set_status(vendor, "WAITING")
    session.flush()
    changed(session, event, "CALL_RETRACTED", capacity=True)
    audit(session, principal, event.id, "vendor.call_retracted", vendor.id, reason=reason)


def start(session: Session, event: Event, vendor: Vendor, operation_id, principal) -> dict:
    require_stage(event, *LIVE)
    op = operation_for(session, event, vendor, operation_id)
    if op.state == "IN_PROGRESS":
        return operation_view(session, op)
    if op.state != "CALLED":
        raise refuse(vendor, "start unloading")
    moment = now()
    if closure_now(session, op.bay_id, moment, moment + timedelta(minutes=1)):
        raise ApiError(409, "STALE_ASSIGNMENT", "The bay is closed.")
    for helper in helper_rows(session, op):
        volunteer = session.get(Volunteer, helper.volunteer_id)
        if closure_now(session, volunteer.id, moment, moment + timedelta(minutes=1)):
            raise ApiError(409, "STALE_ASSIGNMENT", "A reserved helper is not available.")
        helper.state = "ACTIVE"
    op.state, op.actual_start_at = "IN_PROGRESS", moment
    op.expected_end_at = moment + timedelta(minutes=vendor.unload_min)
    set_status(vendor, "UNLOADING")
    session.flush()
    changed(session, event, "UNLOADING_STARTED")
    audit(session, principal, event.id, "vendor.unloading_started", vendor.id)
    return operation_view(session, op)


def finish(session: Session, event: Event, vendor: Vendor, operation_id, principal) -> dict:
    require_stage(event, *LIVE)
    op = operation_for(session, event, vendor, operation_id)
    if op.state == "COMPLETED":
        return operation_view(session, op)
    if op.state != "IN_PROGRESS":
        raise refuse(vendor, "finish unloading")
    op.state, op.actual_end_at = "COMPLETED", now()
    release_helpers(session, op)
    set_status(vendor, "SETTING_UP")
    session.flush()
    changed(session, event, "UNLOADING_FINISHED", capacity=True)
    audit(session, principal, event.id, "vendor.unloading_finished", vendor.id)
    return operation_view(session, op)


def ready(session: Session, event: Event, vendor: Vendor, principal) -> None:
    require_stage(event, *LIVE)
    if vendor.status == "READY":
        return
    if vendor.status != "SETTING_UP":
        raise refuse(vendor, "report ready")
    vendor.ready_at = now()
    set_status(vendor, "READY")
    audit(session, principal, event.id, "vendor.ready", vendor.id)


def correct(session: Session, event: Event, vendor: Vendor, body, principal) -> None:
    """Fix an already recorded time. Nothing new can be recorded and nothing moves state."""
    if event.stage == "CLOSED":
        raise ApiError(409, "INVALID_TRANSITION", "A closed event cannot be changed.")
    ops = list(
        session.scalars(
            select(UnloadingOperation)
            .where(
                UnloadingOperation.vendor_id == vendor.id, UnloadingOperation.state != "RETRACTED"
            )
            .order_by(UnloadingOperation.called_at.desc())
        )
    )
    op = ops[0] if ops else None
    changes = body.model_dump(exclude={"reason"}, exclude_none=True)
    if not changes:
        raise ApiError(422, "VALIDATION_ERROR", "Give at least one time to correct.")
    recorded = {
        "checked_in_at": vendor.checked_in_at,
        "unload_start_at": op.actual_start_at if op else None,
        "unload_end_at": op.actual_end_at if op else None,
        "ready_at": vendor.ready_at,
    }
    if any(recorded[name] is None for name in changes):
        raise ApiError(409, "INVALID_TRANSITION", "That time has not been recorded yet.")
    final = {**recorded, **changes}
    ordered = [final[n] for n in ("checked_in_at", "unload_start_at", "unload_end_at", "ready_at")]
    known = [t for t in ordered if t is not None]
    if any(t > now() for t in known):
        raise ApiError(422, "VALIDATION_ERROR", "A recorded time cannot be in the future.")
    if known != sorted(known):
        raise ApiError(
            422, "VALIDATION_ERROR", "Times must run in order: check-in, start, end, ready."
        )
    if op and ("unload_start_at" in changes or "unload_end_at" in changes):
        clash = session.scalar(
            select(UnloadingOperation.id).where(
                UnloadingOperation.layout_version_id == op.layout_version_id,
                UnloadingOperation.bay_id == op.bay_id,
                UnloadingOperation.id != op.id,
                UnloadingOperation.state.in_(("IN_PROGRESS", "COMPLETED")),
                UnloadingOperation.actual_start_at < (final["unload_end_at"] or now()),
                (UnloadingOperation.actual_end_at.is_(None))
                | (UnloadingOperation.actual_end_at > final["unload_start_at"]),
            )
        )
        if clash:
            raise ApiError(409, "RESOURCE_OCCUPIED", "That overlaps another unloading in the bay.")
    old = {name: str(recorded[name]) for name in changes}
    vendor.checked_in_at = final["checked_in_at"]
    vendor.ready_at = final["ready_at"]
    if op:
        op.actual_start_at, op.actual_end_at = final["unload_start_at"], final["unload_end_at"]
    session.flush()
    audit(
        session,
        principal,
        event.id,
        "vendor.time_corrected",
        vendor.id,
        old=old,
        new={name: str(value) for name, value in changes.items()},
        reason=body.reason,
    )


# --- disruptions ---------------------------------------------------------------------------


def parse(model, details: dict):
    try:
        return model.model_validate(details)
    except ValidationError as error:
        issues = [
            {"field": ".".join(map(str, e["loc"])), "reason": e["msg"]} for e in error.errors()
        ]
        raise ApiError(422, "VALIDATION_ERROR", "Invalid details.", {"issues": issues}) from error


def bay_of(session: Session, event: Event, bay_id) -> LoadingBay:
    layout = published_layout_id(session, event)
    bay = session.get(LoadingBay, (layout, bay_id))
    if bay is None:
        raise not_found()
    return bay


def published_layout_id(session: Session, event: Event):
    from app.modules.venue.service import layout_row

    return layout_row(session, event.id, "PUBLISHED").id


def apply_disruption(session: Session, event: Event, body, principal) -> dict:
    require_stage(event, "ALLOCATION_FINALIZED", "SETUP_ACTIVE", "OPEN")
    require_revision(event, body.expected_revision)
    onsite: list = []
    handlers = {
        "BAY_CLOSED": close_bay,
        "BAY_REOPENED": reopen_bay,
        "UNLOAD_OVERRUN": overrun,
        "DEADLINE_CHANGED": change_deadline,
        "REQUIREMENT_CORRECTION": correct_requirements,
    }
    outcome = handlers[body.type](session, event, body, onsite)
    session.add(
        Disruption(
            id=uuid.uuid4(),
            event_id=event.id,
            type=body.type,
            actor_id=principal.actor_id,
            target_id=body.target_id,
            details=body.details,
            affected_vendor_ids=outcome.affected,
        )
    )
    audit(session, principal, event.id, f"disruption.{body.type.lower()}", body.target_id)
    return {
        "planning_revision": event.planning_revision,
        "job_id": outcome.job_id,
        "affected_vendor_ids": outcome.affected,
        "requires_onsite_intervention": onsite,
    }


def close_bay(session: Session, event: Event, body, onsite: list) -> Outcome:
    details = parse(ClosureDetails, body.details)
    moment = now()
    if details.until_at and details.until_at <= moment:
        raise ApiError(422, "VALIDATION_ERROR", "until_at must be in the future.")
    bay = bay_of(session, event, body.target_id)
    already = session.scalar(
        select(Unavailability).where(
            Unavailability.resource_id == bay.id,
            Unavailability.cleared_at.is_(None),
            Unavailability.end_at.is_(None)
            if details.until_at is None
            else Unavailability.end_at == details.until_at,
        )
    )
    if not already:
        session.add(
            Unavailability(
                event_id=event.id,
                resource_type="BAY",
                resource_id=bay.id,
                start_at=moment,
                end_at=details.until_at,
                reason=details.reason or None,
            )
        )
    for op in session.scalars(
        select(UnloadingOperation).where(
            UnloadingOperation.bay_id == bay.id, UnloadingOperation.state == "IN_PROGRESS"
        )
    ):
        onsite.append(op.id)
    session.flush()
    return changed(session, event, "BAY_CLOSED")


def reopen_bay(session: Session, event: Event, body, onsite: list) -> Outcome:
    bay = bay_of(session, event, body.target_id)
    closures = list(
        session.scalars(
            select(Unavailability).where(
                Unavailability.resource_id == bay.id, Unavailability.cleared_at.is_(None)
            )
        )
    )
    if not closures:
        raise ApiError(409, "INVALID_TRANSITION", "That bay is not closed.")
    for closure in closures:
        closure.cleared_at = now()
    session.flush()
    return changed(session, event, "BAY_REOPENED", capacity=True)


def overrun(session: Session, event: Event, body, onsite: list) -> Outcome:
    details = parse(OverrunDetails, body.details)
    op = session.get(UnloadingOperation, body.target_id)
    if op is None or op.event_id != event.id:
        raise not_found()
    if op.state not in ACTIVE_STATES or details.expected_end_at <= now():
        raise ApiError(409, "INVALID_TRANSITION", "Only a running unloading can overrun.")
    op.expected_end_at = details.expected_end_at
    session.flush()
    return changed(session, event, "UNLOAD_OVERRUN")


def change_deadline(session: Session, event: Event, body, onsite: list) -> Outcome:
    if body.target_id != event.id:
        raise not_found()
    details = parse(DeadlineDetails, body.details)
    values = details.model_dump(exclude_none=True)
    if not values:
        raise ApiError(422, "VALIDATION_ERROR", "Give at least one deadline.")
    merged = {
        "setup_start_at": event.setup_start_at,
        "load_in_end_at": event.load_in_end_at,
        "opening_at": event.opening_at,
        **values,
    }
    try:
        check_order(
            merged["setup_start_at"], merged["load_in_end_at"], merged["opening_at"], event.end_at
        )
    except ValueError as error:
        raise ApiError(422, "VALIDATION_ERROR", str(error)) from error
    extended = merged["load_in_end_at"] > event.load_in_end_at
    for name, value in values.items():
        setattr(event, name, value)
    session.flush()
    return changed(session, event, "DEADLINE_CHANGED", capacity=extended)


def correct_requirements(session: Session, event: Event, body, onsite: list) -> Outcome:
    details = parse(RequirementDetails, body.details)
    values = details.model_dump(exclude_none=True)
    if not values:
        raise ApiError(422, "VALIDATION_ERROR", "Give at least one requirement to correct.")
    vendor = session.get(Vendor, body.target_id)
    if vendor is None or vendor.event_id != event.id:
        raise not_found()
    allocation = next(
        (a for a in active_allocations(session, event.id) if a.vendor_id == vendor.id), None
    )
    if allocation is None:
        raise ApiError(409, "INVALID_TRANSITION", "Only a vendor with a stall can be corrected.")
    fixed_once_loaded = {"unload_min", "helpers_required", "vehicle_type"}
    if vendor.status in LOCKED_FOR_UNLOAD_FIELDS and fixed_once_loaded & values.keys():
        raise ApiError(
            409, "INVALID_TRANSITION", "Unloading has started; retract a called vendor first."
        )
    if vendor.status in ("READY", "CANCELLED", "NO_SHOW") or (
        vendor.status not in ("ALLOCATED", "SCHEDULED", "WAITING") + LOCKED_FOR_UNLOAD_FIELDS
    ):
        raise ApiError(409, "INVALID_TRANSITION", f"A {vendor.status} vendor cannot be corrected.")
    before = {name: getattr(vendor, name) for name in values}
    for name, value in values.items():
        setattr(vendor, name, value)
    stall = session.get(Stall, (allocation.layout_version_id, allocation.stall_id))
    if matching.problems(needs(vendor), facts(stall)):
        for name, value in before.items():
            setattr(vendor, name, value)
        raise ApiError(409, "INCOMPATIBLE_STALL", "The allocated stall cannot meet that need.")
    session.flush()
    refresh_ready_time(session, event, vendor)
    return changed(session, event, "REQUIREMENT_CORRECTION")


def refresh_ready_time(session: Session, event: Event, vendor: Vendor) -> None:
    plan = published_plan(session, event.id)
    if plan is None:
        return
    for row, _ in rows(session, plan.id):
        if row.vendor_id == vendor.id and row.unload_end_at is not None:
            row.estimated_ready_at = row.unload_end_at + timedelta(minutes=vendor.setup_min)


# --- setup issue reports -------------------------------------------------------------------


def report_issue(session: Session, event: Event, vendor: Vendor, description: str, principal):
    require_stage(event, "SETUP_ACTIVE")
    report = VendorReport(
        id=uuid.uuid4(), event_id=event.id, vendor_id=vendor.id, description=description
    )
    session.add(report)
    session.add(
        Notification(
            event_id=event.id,
            subject_type="ORGANISER",
            subject_id=event.owner_id,
            kind="SETUP_ISSUE_REPORTED",
            payload={"vendor_id": str(vendor.id), "message": f"{vendor.name} reported an issue."},
        )
    )
    session.flush()
    audit(session, principal, event.id, "vendor.issue_reported", vendor.id)
    return report


def unfinished_unloading(session: Session, event: Event) -> int:
    return len(
        list(
            session.scalars(
                select(UnloadingOperation.id).where(
                    UnloadingOperation.event_id == event.id,
                    UnloadingOperation.state.in_(ACTIVE_STATES),
                )
            )
        )
    )
