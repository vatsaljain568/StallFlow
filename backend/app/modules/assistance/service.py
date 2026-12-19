"""Assistance requests. Callers hold the event row lock, so checks and writes cannot interleave.

A helper holds at most one thing at a time: an unloading operation or an assistance request.
The unique index on unreleased holds is the last guard behind the idle checks here.
"""

import uuid
from datetime import timedelta

from sqlalchemy import func, select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from app.core.errors import ApiError
from app.core.orm import audit, now
from app.modules.allocation.service import active_allocations
from app.modules.assistance.models import AssistanceNote, AssistanceRequest
from app.modules.events.access import not_found, require_stage
from app.modules.events.models import Event
from app.modules.notifications.models import Notification
from app.modules.operations.models import ActiveHelperAssignment, VendorReport
from app.modules.operations.service import helper_unavailable
from app.modules.participants.models import Vendor, Volunteer
from app.modules.venue.models import Stall, Zone

OPEN_STATES = ("OPEN", "ASSIGNED", "IN_PROGRESS")


def tell(session: Session, event: Event, subject_type, subject_id, kind, request, message) -> None:
    session.add(
        Notification(
            event_id=event.id,
            subject_type=subject_type,
            subject_id=subject_id,
            kind=kind,
            payload={"message": message, "assistance_request_id": str(request.id)},
        )
    )


def tell_organiser(session, event, kind, request, message) -> None:
    tell(session, event, "ORGANISER", event.owner_id, kind, request, message)


def holds(session: Session, request_id, live_only=True) -> list[ActiveHelperAssignment]:
    query = select(ActiveHelperAssignment).where(
        ActiveHelperAssignment.assistance_request_id == request_id
    )
    if live_only:
        query = query.where(ActiveHelperAssignment.state != "RELEASED")
    return list(session.scalars(query.order_by(ActiveHelperAssignment.volunteer_id)))


def release(session: Session, request: AssistanceRequest) -> list[uuid.UUID]:
    freed = []
    for hold in holds(session, request.id):
        hold.state = "RELEASED"
        freed.append(hold.volunteer_id)
    return freed


def vendor_zone(session: Session, event: Event, vendor: Vendor) -> Zone | None:
    for allocation in active_allocations(session, event.id):
        if allocation.vendor_id == vendor.id:
            stall = session.get(Stall, (allocation.layout_version_id, allocation.stall_id))
            return session.get(Zone, stall.zone_id) if stall and stall.zone_id else None
    return None


def has_stall(session: Session, event: Event, vendor: Vendor) -> bool:
    return any(a.vendor_id == vendor.id for a in active_allocations(session, event.id))


def zone_role(zone: Zone | None, volunteer: Volunteer) -> str:
    if zone and zone.primary_volunteer_id == volunteer.id:
        return "PRIMARY"
    if zone and str(volunteer.id) in zone.general_volunteer_ids:
        return "GENERAL"
    return "OTHER"


def eligible(session: Session, event: Event, vendor: Vendor) -> list[tuple[Volunteer, str]]:
    """Active, available, on shift and idle, primary first, then general, then the rest."""
    zone = vendor_zone(session, event, vendor)
    moment = now()
    busy = set(
        session.scalars(
            select(ActiveHelperAssignment.volunteer_id).where(
                ActiveHelperAssignment.event_id == event.id,
                ActiveHelperAssignment.state != "RELEASED",
            )
        )
    )
    found = []
    for volunteer in session.scalars(
        select(Volunteer).where(Volunteer.event_id == event.id, Volunteer.active)
    ):
        if volunteer.id in busy:
            continue
        if helper_unavailable(session, volunteer, moment, moment + timedelta(minutes=1)):
            continue
        found.append((volunteer, zone_role(zone, volunteer)))
    order = {"PRIMARY": 0, "GENERAL": 1, "OTHER": 2}
    return sorted(found, key=lambda pair: (order[pair[1]], pair[0].name, str(pair[0].id)))


def create(session: Session, event: Event, vendor: Vendor, body, principal) -> AssistanceRequest:
    require_stage(event, "OPEN")
    if not has_stall(session, event, vendor):
        raise ApiError(409, "INVALID_TRANSITION", "Only a vendor with a stall can ask for help.")
    request = AssistanceRequest(
        id=uuid.uuid4(),
        event_id=event.id,
        vendor_id=vendor.id,
        category=body.category,
        description=body.description,
        priority=body.priority,
        requested_helpers=body.helpers_requested,
    )
    session.add(request)
    session.flush()
    enough = len(eligible(session, event, vendor)) >= request.requested_helpers
    request.queue_reason = "AWAITING_ASSIGNMENT" if enough else "NOT_ENOUGH_HELPERS"
    tell_organiser(
        session, event, "ASSISTANCE_REQUESTED", request, f"{vendor.name} asked for help."
    )
    if not enough:
        tell_organiser(
            session, event, "ASSISTANCE_QUEUED", request, "Not enough free helpers; it is queued."
        )
    audit(session, principal, event.id, "assistance.requested", request.id)
    return request


def reserve(session: Session, event, request, volunteers: list[Volunteer], principal) -> None:
    try:
        with session.begin_nested():
            for volunteer in volunteers:
                session.add(
                    ActiveHelperAssignment(
                        id=uuid.uuid4(),
                        event_id=event.id,
                        volunteer_id=volunteer.id,
                        assistance_request_id=request.id,
                    )
                )
            session.flush()
    except IntegrityError as error:
        raise ApiError(409, "RESOURCE_OCCUPIED", "A helper was just taken.") from error
    request.state, request.queue_reason = "ASSIGNED", None
    vendor = session.get(Vendor, request.vendor_id)
    for volunteer in volunteers:
        tell(
            session,
            event,
            "VOLUNTEER",
            volunteer.id,
            "ASSISTANCE_ASSIGNED",
            request,
            f"You are assigned to help {vendor.name}.",
        )
    tell(
        session,
        event,
        "VENDOR",
        vendor.id,
        "ASSISTANCE_ASSIGNED",
        request,
        "Helpers are on their way.",
    )
    audit(
        session,
        principal,
        event.id,
        "assistance.assigned",
        request.id,
        volunteers=[str(v.id) for v in volunteers],
    )


def assign(session: Session, event: Event, request, volunteer_ids, principal) -> None:
    require_stage(event, "OPEN")
    wanted = sorted(set(volunteer_ids), key=str)
    if (
        request.state == "ASSIGNED"
        and [h.volunteer_id for h in holds(session, request.id)] == wanted
    ):
        return
    if request.state != "OPEN":
        raise ApiError(409, "INVALID_TRANSITION", f"A {request.state} request cannot be assigned.")
    if len(wanted) != request.requested_helpers or len(wanted) != len(volunteer_ids):
        raise ApiError(
            422,
            "VALIDATION_ERROR",
            f"Exactly {request.requested_helpers} different helper(s) are needed.",
        )
    vendor = session.get(Vendor, request.vendor_id)
    free = {v.id for v, _ in eligible(session, event, vendor)}
    volunteers = []
    for volunteer_id in wanted:
        volunteer = session.get(Volunteer, volunteer_id)
        if volunteer is None or volunteer.event_id != event.id:
            raise not_found()
        if volunteer.id not in free:
            held = session.scalar(
                select(ActiveHelperAssignment.id).where(
                    ActiveHelperAssignment.volunteer_id == volunteer.id,
                    ActiveHelperAssignment.state != "RELEASED",
                )
            )
            if held:
                raise ApiError(409, "RESOURCE_OCCUPIED", f"{volunteer.name} is busy.")
            raise ApiError(409, "RESOURCE_UNAVAILABLE", f"{volunteer.name} is not available.")
        volunteers.append(volunteer)
    reserve(session, event, request, volunteers, principal)


def auto_assign(session: Session, event: Event, request, principal) -> None:
    require_stage(event, "OPEN")
    if request.state != "OPEN":
        raise ApiError(409, "INVALID_TRANSITION", f"A {request.state} request cannot be assigned.")
    vendor = session.get(Vendor, request.vendor_id)
    chosen = [v for v, _ in eligible(session, event, vendor)][: request.requested_helpers]
    if len(chosen) < request.requested_helpers:
        request.queue_reason = "NOT_ENOUGH_HELPERS"
        tell_organiser(
            session, event, "ASSISTANCE_QUEUED", request, "Not enough free helpers; still queued."
        )
        return
    reserve(session, event, request, chosen, principal)


def start(session: Session, event: Event, request, principal) -> None:
    require_stage(event, "OPEN")
    if request.state == "IN_PROGRESS":
        return
    if request.state != "ASSIGNED":
        raise ApiError(409, "INVALID_TRANSITION", f"A {request.state} request cannot be started.")
    for hold in holds(session, request.id):
        hold.state = "ACTIVE"
    request.state, request.started_at = "IN_PROGRESS", now()
    tell(
        session,
        event,
        "VENDOR",
        request.vendor_id,
        "ASSISTANCE_STARTED",
        request,
        "Help has started.",
    )
    audit(session, principal, event.id, "assistance.started", request.id)


def unable(session: Session, event: Event, request, reason: str, principal) -> None:
    """A helper says they cannot finish. Nothing is released until the organiser decides."""
    require_stage(event, "OPEN")
    if principal.actor_id not in [h.volunteer_id for h in holds(session, request.id)]:
        raise ApiError(409, "INVALID_TRANSITION", "You are no longer on this request.")
    name = session.get(Volunteer, principal.actor_id).name
    add_note(session, event, request, f"Unable to complete: {reason}", principal)
    tell_organiser(
        session,
        event,
        "HELPER_UNABLE",
        request,
        f"{name} cannot complete a help request: {reason}. Requeue or reassign it.",
    )
    audit(session, principal, event.id, "assistance.unable", request.id, reason=reason)


def freed_alert(session: Session, event: Event, exclude=None) -> None:
    if event.stage != "OPEN":
        return
    waiting = session.scalars(
        select(AssistanceRequest).where(
            AssistanceRequest.event_id == event.id,
            AssistanceRequest.state == "OPEN",
            AssistanceRequest.id != exclude,
        )
    ).first()
    if waiting:
        tell_organiser(
            session, event, "HELPER_FREED", waiting, "A helper is free and requests are waiting."
        )


def finish(session: Session, event, request, state: str, principal, action: str, **meta) -> None:
    freed = release(session, request)
    request.state = state
    for volunteer_id in freed:
        tell(
            session,
            event,
            "VOLUNTEER",
            volunteer_id,
            f"ASSISTANCE_{state}",
            request,
            f"The help request is now {state.lower()}.",
        )
    tell(
        session,
        event,
        "VENDOR",
        request.vendor_id,
        f"ASSISTANCE_{state}",
        request,
        f"Your help request is {state.lower()}.",
    )
    audit(session, principal, event.id, action, request.id, **meta)
    if freed:
        freed_alert(session, event, exclude=request.id)


def resolve(session: Session, event: Event, request, note: str, principal) -> None:
    require_stage(event, "OPEN")
    if request.state == "RESOLVED":
        return
    if request.state not in ("ASSIGNED", "IN_PROGRESS"):
        raise ApiError(409, "INVALID_TRANSITION", f"A {request.state} request cannot be resolved.")
    request.resolution_note, request.resolved_at = note, now()
    finish(session, event, request, "RESOLVED", principal, "assistance.resolved")


def requeue(session: Session, event: Event, request, body, principal) -> None:
    require_stage(event, "OPEN")
    if request.state not in ("ASSIGNED", "IN_PROGRESS"):
        raise ApiError(409, "INVALID_TRANSITION", f"A {request.state} request cannot be requeued.")
    if request.state == "IN_PROGRESS" and not body.confirmed_released:
        raise ApiError(
            409, "CONFIRMATION_REQUIRED", "Confirm the helpers have really stopped working."
        )
    freed = release(session, request)
    request.state, request.started_at = "OPEN", None
    request.queue_reason = "AWAITING_ASSIGNMENT"
    for volunteer_id in freed:
        tell(
            session,
            event,
            "VOLUNTEER",
            volunteer_id,
            "ASSISTANCE_REQUEUED",
            request,
            "You were taken off this request.",
        )
    tell(
        session,
        event,
        "VENDOR",
        request.vendor_id,
        "ASSISTANCE_REQUEUED",
        request,
        "Your request is waiting for new helpers.",
    )
    audit(session, principal, event.id, "assistance.requeued", request.id, reason=body.reason)
    if freed:
        freed_alert(session, event, exclude=request.id)


def cancel(session: Session, event: Event, request, body, principal, is_vendor: bool) -> None:
    if request.state == "CANCELLED":
        return
    if request.state in ("RESOLVED",):
        raise ApiError(409, "INVALID_TRANSITION", "A resolved request cannot be cancelled.")
    if is_vendor and request.state not in ("OPEN", "ASSIGNED"):
        raise ApiError(
            409, "INVALID_TRANSITION", "Ask the organiser to stop work that has started."
        )
    if request.state == "IN_PROGRESS" and not body.confirmed_released:
        raise ApiError(
            409, "CONFIRMATION_REQUIRED", "Confirm the helpers have really stopped working."
        )
    request.cancel_reason, request.cancelled_at = body.reason, now()
    finish(
        session, event, request, "CANCELLED", principal, "assistance.cancelled", reason=body.reason
    )


def change(session: Session, event: Event, request, body, principal) -> None:
    require_stage(event, "OPEN")
    if request.state in ("RESOLVED", "CANCELLED"):
        raise ApiError(409, "INVALID_TRANSITION", f"A {request.state} request cannot change.")
    if body.priority is None and body.helpers_requested is None:
        raise ApiError(422, "VALIDATION_ERROR", "Give a priority or a helper count.")
    if body.helpers_requested is not None and body.helpers_requested != request.requested_helpers:
        if request.state not in ("OPEN", "ASSIGNED"):
            raise ApiError(
                409, "INVALID_TRANSITION", "The helper count cannot change once work has started."
            )
        request.requested_helpers = body.helpers_requested
        if request.state == "ASSIGNED":
            freed = release(session, request)
            request.state, request.queue_reason = "OPEN", "AWAITING_ASSIGNMENT"
            for volunteer_id in freed:
                tell(
                    session,
                    event,
                    "VOLUNTEER",
                    volunteer_id,
                    "ASSISTANCE_REQUEUED",
                    request,
                    "You were taken off this request.",
                )
    if body.priority is not None:
        request.priority = body.priority
    audit(session, principal, event.id, "assistance.changed", request.id, reason=body.reason)


def add_note(session: Session, event: Event, request, note: str, principal) -> AssistanceNote:
    if request.state in ("RESOLVED", "CANCELLED"):
        raise ApiError(409, "INVALID_TRANSITION", f"A {request.state} request is closed.")
    row = AssistanceNote(
        id=uuid.uuid4(),
        event_id=event.id,
        assistance_request_id=request.id,
        actor_type=principal.actor_type,
        actor_id=principal.actor_id,
        note=note,
    )
    session.add(row)
    session.flush()
    return row


def feedback(session: Session, event: Event, request, vendor: Vendor, text: str, principal):
    if request.state not in ("ASSIGNED", "IN_PROGRESS", "RESOLVED"):
        raise ApiError(409, "INVALID_TRANSITION", "Nothing has been worked on yet.")
    report = VendorReport(
        id=uuid.uuid4(),
        event_id=event.id,
        vendor_id=vendor.id,
        kind="ASSISTANCE_FEEDBACK",
        assistance_request_id=request.id,
        description=text,
    )
    session.add(report)
    tell_organiser(session, event, "ASSISTANCE_FEEDBACK", request, f"{vendor.name} sent feedback.")
    session.flush()
    return report


def helper_changed(session: Session, event: Event, volunteer: Volunteer, available: bool) -> None:
    """Tell the organiser when an assigned helper drops out or a helper frees up."""
    if event.stage != "OPEN":
        return
    if not available:
        hold = session.scalar(
            select(ActiveHelperAssignment).where(
                ActiveHelperAssignment.volunteer_id == volunteer.id,
                ActiveHelperAssignment.assistance_request_id.is_not(None),
                ActiveHelperAssignment.state != "RELEASED",
            )
        )
        if hold:
            request = session.get(AssistanceRequest, hold.assistance_request_id)
            tell_organiser(
                session,
                event,
                "ASSIGNED_HELPER_UNAVAILABLE",
                request,
                f"{volunteer.name} can no longer help; requeue or reassign.",
            )
        return
    freed_alert(session, event)


def close_out(session: Session, event: Event, principal) -> None:
    """Closing the event cancels what has not started and frees every helper."""
    for request in session.scalars(
        select(AssistanceRequest).where(
            AssistanceRequest.event_id == event.id,
            AssistanceRequest.state.in_(("OPEN", "ASSIGNED")),
        )
    ):
        request.cancel_reason, request.cancelled_at = "Event closed", now()
        freed = release(session, request)
        request.state = "CANCELLED"
        tell(
            session,
            event,
            "VENDOR",
            request.vendor_id,
            "ASSISTANCE_CANCELLED",
            request,
            "The event closed, so this request was cancelled.",
        )
        for volunteer_id in freed:
            tell(
                session,
                event,
                "VOLUNTEER",
                volunteer_id,
                "ASSISTANCE_CANCELLED",
                request,
                "The event closed.",
            )
        audit(session, principal, event.id, "assistance.cancelled_on_close", request.id)


def in_progress_count(session: Session, event: Event) -> int:
    return (
        session.scalar(
            select(func.count())
            .select_from(AssistanceRequest)
            .where(AssistanceRequest.event_id == event.id, AssistanceRequest.state == "IN_PROGRESS")
        )
        or 0
    )
