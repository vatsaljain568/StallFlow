"""Actual and projected numbers for one event. Reads only; nothing here changes state."""

from collections import Counter
from datetime import datetime, timedelta

from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app.core.orm import now
from app.modules.allocation.service import active_allocations
from app.modules.assistance.models import AssistanceRequest
from app.modules.auction import service as auction
from app.modules.events.models import Event
from app.modules.operations.models import ActiveHelperAssignment, Disruption, UnloadingOperation
from app.modules.participants.models import Vendor, Volunteer
from app.modules.scheduling.models import ScheduleVersion
from app.modules.scheduling.snapshot import published_plan, rows
from app.modules.venue.models import LoadingBay
from app.modules.venue.service import layout_row

OPEN_WORK = ("OPEN", "ASSIGNED", "IN_PROGRESS")


def minutes(delta: timedelta) -> float:
    return delta.total_seconds() / 60


def spread(values: list[float], with_max: bool = True) -> dict:
    result = {"mean": round(sum(values) / len(values), 2) if values else None}
    if with_max:
        result["max"] = round(max(values), 2) if values else None
    result["sample_size"] = len(values)
    return result


def overlap_min(start: datetime, end: datetime, low: datetime, high: datetime) -> float:
    return max(0.0, minutes(min(end, high) - max(start, low)))


def percent(part: float, whole: float) -> float:
    return round(min(100.0, 100 * part / whole), 2) if whole > 0 else 0.0


def actual(session: Session, event: Event, moment: datetime, window: tuple) -> dict:
    low, high = window
    stalled = {a.vendor_id for a in active_allocations(session, event.id)}
    everyone = list(session.scalars(select(Vendor).where(Vendor.event_id == event.id)))
    vendors = {v.id: v for v in everyone if v.id in stalled}
    ready = [v for v in vendors.values() if v.ready_at]
    operations = [
        op
        for op in session.scalars(
            select(UnloadingOperation).where(
                UnloadingOperation.event_id == event.id,
                UnloadingOperation.actual_start_at.is_not(None),
            )
        )
        if op.vendor_id in vendors
    ]
    waits = [
        max(0.0, minutes(op.actual_start_at - vendors[op.vendor_id].checked_in_at))
        for op in operations
        if vendors[op.vendor_id].checked_in_at
    ]
    setups = [
        max(0.0, minutes(vendors[op.vendor_id].ready_at - op.actual_end_at))
        for op in operations
        if op.actual_end_at and vendors[op.vendor_id].ready_at
    ]
    bay_end = min(moment, event.load_in_end_at)
    layout = layout_row(session, event.id, "PUBLISHED")
    bays = (
        list(
            session.scalars(
                select(LoadingBay).where(
                    LoadingBay.layout_version_id == layout.id, LoadingBay.active
                )
            )
        )
        if layout
        else []
    )
    bay_minutes = sum(
        overlap_min(
            b.availability_start_at or event.setup_start_at,
            b.availability_end_at or event.load_in_end_at,
            event.setup_start_at,
            bay_end,
        )
        for b in bays
    )
    bay_busy = sum(
        overlap_min(op.actual_start_at, op.actual_end_at or moment, event.setup_start_at, bay_end)
        for op in operations
    )
    return {
        "vendors_total": len(vendors),
        "vendors_by_status": dict(Counter(v.status for v in everyone)),
        "ready_count": len(ready),
        "ready_before_opening_count": sum(1 for v in ready if v.ready_at <= event.opening_at),
        "waiting_not_started_count": sum(1 for v in vendors.values() if v.status == "WAITING"),
        "wait_min": spread(waits),
        "setup_min": spread(setups, with_max=False),
        "bay_utilisation_pct": percent(bay_busy, bay_minutes),
        "volunteer_utilisation_pct": helper_utilisation(session, event, moment, low, high),
    }


def helper_utilisation(session, event, moment, low, high) -> float:
    shifts = sum(
        overlap_min(v.shift_start_at, v.shift_end_at, low, high)
        for v in session.scalars(
            select(Volunteer).where(Volunteer.event_id == event.id, Volunteer.active)
        )
        if v.shift_start_at and v.shift_end_at
    )
    busy = 0.0
    held = session.execute(
        select(UnloadingOperation, func.count(ActiveHelperAssignment.id))
        .join(ActiveHelperAssignment, ActiveHelperAssignment.operation_id == UnloadingOperation.id)
        .where(
            UnloadingOperation.event_id == event.id, UnloadingOperation.actual_start_at.is_not(None)
        )
        .group_by(UnloadingOperation.id)
    )
    for op, helpers in held:
        busy += helpers * overlap_min(op.actual_start_at, op.actual_end_at or moment, low, high)
    asked = session.execute(
        select(AssistanceRequest, func.count(ActiveHelperAssignment.id))
        .join(
            ActiveHelperAssignment,
            ActiveHelperAssignment.assistance_request_id == AssistanceRequest.id,
        )
        .where(AssistanceRequest.event_id == event.id, AssistanceRequest.started_at.is_not(None))
        .group_by(AssistanceRequest.id)
    )
    for request, helpers in asked:
        end = request.resolved_at or request.cancelled_at or moment
        busy += helpers * overlap_min(request.started_at, end, low, high)
    return percent(busy, shifts)


def projected(session: Session, event: Event) -> dict:
    plan = published_plan(session, event.id)
    found = [row for row, _ in rows(session, plan.id)] if plan else []
    placed = [r for r in found if r.unload_start_at is not None]
    on_time = sum(1 for r in placed if r.classification == "ON_TIME")
    return {
        "on_time_count": on_time,
        "late_count": len(placed) - on_time,
        "unscheduled_count": len(found) - len(placed),
        "denominator": len(found),
    }


def schedule(session: Session, event: Event) -> dict:
    versions = list(
        session.scalars(
            select(ScheduleVersion).where(
                ScheduleVersion.event_id == event.id, ScheduleVersion.published_at.is_not(None)
            )
        )
    )
    return {
        "published_versions": len(versions),
        "replans": sum(1 for v in versions if v.kind == "REPLAN"),
    }


def assistance(session: Session, event: Event) -> dict:
    requests = list(
        session.scalars(select(AssistanceRequest).where(AssistanceRequest.event_id == event.id))
    )
    resolved = [r for r in requests if r.state == "RESOLVED" and r.resolved_at]
    return {
        "request_count": len(requests),
        "resolved_count": len(resolved),
        "resolution_min": spread(
            [minutes(r.resolved_at - r.created_at) for r in resolved], with_max=False
        ),
    }


def unresolved(session: Session, event: Event, plan_view: dict) -> dict:
    plan = published_plan(session, event.id)
    stale = sum(1 for row, _ in rows(session, plan.id) if row.validity == "STALE") if plan else 0
    count = lambda query: session.scalar(query) or 0  # noqa: E731
    return {
        "unscheduled_vendors": plan_view["unscheduled_count"],
        "stale_assignments": stale,
        "disruption_count": count(
            select(func.count()).select_from(Disruption).where(Disruption.event_id == event.id)
        ),
        "planning_revision": event.planning_revision,
        "open_assistance_requests": count(
            select(func.count())
            .select_from(AssistanceRequest)
            .where(AssistanceRequest.event_id == event.id, AssistanceRequest.state.in_(OPEN_WORK))
        ),
        "unfinished_unloading": count(
            select(func.count())
            .select_from(UnloadingOperation)
            .where(
                UnloadingOperation.event_id == event.id,
                UnloadingOperation.state.in_(("CALLED", "IN_PROGRESS")),
            )
        ),
    }


def report(session: Session, event: Event) -> dict:
    moment = now()
    low = event.setup_start_at
    high = max(low, min(moment, event.end_at))
    plan_view = projected(session, event)
    return {
        "event_id": event.id,
        "observed_from": low,
        "observed_to": high,
        "actual": actual(session, event, moment, (low, high)),
        "projected": plan_view,
        "schedule": schedule(session, event),
        "assistance": assistance(session, event),
        "unresolved": unresolved(session, event, plan_view),
        "premium": auction.premium_report(session, event),
    }
