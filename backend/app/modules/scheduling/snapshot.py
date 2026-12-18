"""Freezes one event revision into plain data for the solver and validator."""

import math
from datetime import datetime, timedelta

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.core.orm import now
from app.modules.allocation.service import active_allocations
from app.modules.events.models import Event
from app.modules.operations.models import ActiveHelperAssignment, UnloadingOperation
from app.modules.participants.models import Unavailability, Vendor, Volunteer
from app.modules.scheduling.models import ScheduleAssignment, ScheduleHelper, ScheduleVersion
from app.modules.venue.models import LoadingBay
from app.modules.venue.service import layout_row


class Clock:
    """Whole minutes since setup start. Availability rounds up and deadlines round down."""

    def __init__(self, origin: datetime):
        self.origin = origin

    def up(self, moment: datetime) -> int:
        return max(0, math.ceil((moment - self.origin).total_seconds() / 60))

    def down(self, moment: datetime) -> int:
        return max(0, math.floor((moment - self.origin).total_seconds() / 60))

    def at(self, minutes: int | None) -> datetime | None:
        return None if minutes is None else self.origin + timedelta(minutes=minutes)


def published_plan(session: Session, event_id) -> ScheduleVersion | None:
    return session.scalar(
        select(ScheduleVersion).where(
            ScheduleVersion.event_id == event_id, ScheduleVersion.status == "PUBLISHED"
        )
    )


def rows(session: Session, version_id) -> list[tuple[ScheduleAssignment, list[str]]]:
    assignments = session.scalars(
        select(ScheduleAssignment)
        .where(ScheduleAssignment.schedule_version_id == version_id)
        .order_by(ScheduleAssignment.unload_start_at, ScheduleAssignment.vendor_id)
    ).all()
    helpers: dict = {}
    for helper in session.scalars(
        select(ScheduleHelper).where(ScheduleHelper.assignment_id.in_([a.id for a in assignments]))
    ):
        helpers.setdefault(helper.assignment_id, []).append(str(helper.volunteer_id))
    return [(a, sorted(helpers.get(a.id, []))) for a in assignments]


def as_minutes(clock: Clock, row: ScheduleAssignment, helpers: list[str]) -> dict:
    scheduled = row.unload_start_at is not None
    return {
        "vendor_id": str(row.vendor_id),
        "bay_id": str(row.bay_id) if row.bay_id else None,
        "volunteer_ids": helpers,
        "arrival": clock.up(row.recommended_arrival_at) if scheduled else None,
        "start": clock.up(row.unload_start_at) if scheduled else None,
        "end": clock.up(row.unload_end_at) if scheduled else None,
        "ready": clock.up(row.estimated_ready_at) if scheduled else None,
        "classification": row.classification,
        "reason_codes": row.reason_codes,
    }


def arrival(clock: Clock, vendor: Vendor) -> int:
    """A real check-in is a past fact, so it is not rounded up."""
    if vendor.checked_in_at:
        return clock.down(vendor.checked_in_at)
    return clock.up(vendor.eta_at)


def waited(clock: Clock, vendor: Vendor, floor: int) -> int:
    """Minutes a checked-in vendor has already stood waiting at the planning moment."""
    return max(0, floor - arrival(clock, vendor)) if vendor.checked_in_at else 0


def occupancy(session: Session, event: Event, clock: Clock) -> tuple[dict, dict, set]:
    """Bays and helpers held by called or started work, and vendors whose work is locked."""
    busy_bays: dict = {}
    busy_helpers: dict = {}
    frozen: set = set()
    moment = now()
    for op in session.scalars(
        select(UnloadingOperation).where(UnloadingOperation.event_id == event.id)
    ):
        if op.state == "RETRACTED":
            continue
        frozen.add(str(op.vendor_id))
        if op.state == "COMPLETED":
            continue
        start = clock.down(op.actual_start_at or op.called_at)
        # An overdue unloading keeps its bay and helpers until it is really released.
        end = max(clock.up(max(op.expected_end_at, moment + timedelta(minutes=1))), start + 1)
        busy_bays.setdefault(op.bay_id, []).append([start, end])
        for helper in session.scalars(
            select(ActiveHelperAssignment).where(
                ActiveHelperAssignment.operation_id == op.id,
                ActiveHelperAssignment.state != "RELEASED",
            )
        ):
            busy_helpers.setdefault(helper.volunteer_id, []).append([start, end])
    return busy_bays, busy_helpers, frozen


def build(session: Session, event: Event, moment: datetime | None = None) -> dict:
    """With a moment, nothing is planned before it (used when generating)."""
    clock = Clock(event.setup_start_at)
    floor = clock.up(moment) if moment else 0
    cutoff = clock.down(event.load_in_end_at)
    allocated = {a.vendor_id for a in active_allocations(session, event.id)}
    busy_bays, busy_helpers, frozen = occupancy(session, event, clock)
    vendors = [
        {
            "id": str(v.id),
            "vehicle": v.vehicle_type,
            "earliest": max(floor, arrival(clock, v)),
            "waited": waited(clock, v, floor),
            "unload": v.unload_min,
            "setup": v.setup_min,
            "helpers": v.helpers_required,
        }
        for v in session.scalars(
            select(Vendor)
            .where(
                Vendor.event_id == event.id,
                Vendor.status.in_(("ALLOCATED", "SCHEDULED", "WAITING")),
            )
            .order_by(Vendor.id)
        )
        if v.id in allocated
    ]
    blocks: dict = {}
    for block in session.scalars(
        select(Unavailability).where(
            Unavailability.event_id == event.id, Unavailability.cleared_at.is_(None)
        )
    ):
        end = clock.up(block.end_at) if block.end_at else cutoff
        span = [clock.down(block.start_at), min(end, cutoff)]
        if span[1] > span[0]:
            blocks.setdefault(block.resource_id, []).append(span)
    layout = layout_row(session, event.id, "PUBLISHED")
    bays = [
        {
            "id": str(b.id),
            "vehicles": b.allowed_vehicle_types,
            "start": clock.up(b.availability_start_at or event.setup_start_at),
            "end": min(cutoff, clock.down(b.availability_end_at or event.load_in_end_at)),
            "blocked": blocks.get(b.id, []),
            "busy": busy_bays.get(b.id, []),
        }
        for b in session.scalars(
            select(LoadingBay)
            .where(LoadingBay.layout_version_id == layout.id, LoadingBay.active)
            .order_by(LoadingBay.code)
        )
    ]
    volunteers = [
        {
            "id": str(v.id),
            "start": clock.up(v.shift_start_at),
            "end": min(cutoff, clock.down(v.shift_end_at)),
            "blocked": blocks.get(v.id, []),
            "busy": busy_helpers.get(v.id, []),
        }
        for v in session.scalars(
            select(Volunteer)
            .where(Volunteer.event_id == event.id, Volunteer.active)
            .order_by(Volunteer.id)
        )
        if v.shift_start_at and v.shift_end_at
    ]
    plan = published_plan(session, event.id)
    previous = {}
    if plan:
        for row, helpers in rows(session, plan.id):
            if row.unload_start_at is not None and str(row.vendor_id) not in frozen:
                previous[str(row.vendor_id)] = as_minutes(clock, row, helpers)
    return {
        "revision": event.planning_revision,
        "origin": event.setup_start_at.isoformat(),
        "layout_version_id": str(layout.id),
        "opening": clock.down(event.opening_at),
        "buffer": event.arrival_buffer_min,
        "vendors": vendors,
        "bays": bays,
        "volunteers": volunteers,
        "previous": previous,
        "frozen": sorted(frozen),
    }
