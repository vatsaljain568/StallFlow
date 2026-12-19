import uuid

from fastapi import APIRouter, Depends
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.core.errors import ApiError
from app.core.orm import audit
from app.modules.assistance import service
from app.modules.assistance.models import AssistanceNote, AssistanceRequest
from app.modules.assistance.schemas import (
    AssignIn,
    CancelIn,
    FeedbackIn,
    NoteIn,
    RequestIn,
    RequestPatch,
    RequeueIn,
    ResolveIn,
    StartIn,
    UnableIn,
)
from app.modules.auth.principal import DbSession, Principal, current_principal, require_organiser
from app.modules.events.access import member_event, not_found
from app.modules.operations.models import ActiveHelperAssignment
from app.modules.participants.access import own_vendor
from app.modules.participants.models import Vendor, Volunteer
from app.modules.participants.router import is_available

router = APIRouter(prefix="/events/{event_id}", tags=["assistance"])


def forbidden() -> ApiError:
    return ApiError(403, "FORBIDDEN", "Not available to your role.")


def helper_ids(session: Session, request_id) -> set[uuid.UUID]:
    return set(
        session.scalars(
            select(ActiveHelperAssignment.volunteer_id).where(
                ActiveHelperAssignment.assistance_request_id == request_id
            )
        )
    )


def can_see(session, principal, request) -> bool:
    if principal.actor_type == "ORGANISER":
        return True
    if principal.actor_type == "VENDOR":
        return request.vendor_id == principal.actor_id
    return principal.actor_id in helper_ids(session, request.id)


def scoped(session, principal, event_id, request_id, lock=False):
    """The request, if this person may see it. Anything else looks like it does not exist."""
    event = member_event(session, principal, event_id, lock)
    request = session.get(AssistanceRequest, request_id)
    if request is None or request.event_id != event.id or not can_see(session, principal, request):
        raise not_found()
    return event, request


def view(session: Session, request: AssistanceRequest, principal: Principal) -> dict:
    vendor = session.get(Vendor, request.vendor_id)
    names = {
        v.id: v.name
        for v in session.scalars(select(Volunteer).where(Volunteer.event_id == request.event_id))
    }
    result = {
        "id": request.id,
        "vendor_id": request.vendor_id,
        "vendor_name": vendor.name,
        "category": request.category,
        "description": request.description,
        "priority": request.priority,
        "helpers_requested": request.requested_helpers,
        "state": request.state,
        "queue_reason": request.queue_reason if request.state == "OPEN" else None,
        "resolution_note": request.resolution_note,
        "cancel_reason": request.cancel_reason,
        "created_at": request.created_at,
        "started_at": request.started_at,
        "resolved_at": request.resolved_at,
        "assignments": [
            {"volunteer_id": h.volunteer_id, "name": names.get(h.volunteer_id), "state": h.state}
            for h in service.holds(session, request.id)
        ],
    }
    if principal.actor_type != "VENDOR":
        notes = session.scalars(
            select(AssistanceNote)
            .where(AssistanceNote.assistance_request_id == request.id)
            .order_by(AssistanceNote.created_at, AssistanceNote.id)
        )
        result["notes"] = [
            {
                "id": n.id,
                "actor_type": n.actor_type,
                "actor_id": n.actor_id,
                "note": n.note,
                "created_at": n.created_at,
            }
            for n in notes
        ]
    return result


def worker_or_owner(principal: Principal) -> None:
    if principal.actor_type == "VENDOR":
        raise forbidden()


def contact(session: Session, volunteer_id) -> dict | None:
    volunteer = session.get(Volunteer, volunteer_id) if volunteer_id else None
    if volunteer is None:
        return None
    return {
        "volunteer_id": volunteer.id,
        "name": volunteer.name,
        "available": is_available(session, volunteer) and volunteer.active,
        "contact_phone": volunteer.contact_phone if volunteer.share_contact else None,
    }


@router.get("/vendors/{vendor_id}/assigned-volunteer")
def assigned_volunteer(
    event_id: uuid.UUID,
    vendor_id: uuid.UUID,
    principal: Principal = Depends(current_principal),
    session: Session = DbSession,
):
    event, vendor = own_vendor(session, principal, event_id, vendor_id)
    zone = service.vendor_zone(session, event, vendor)
    return {
        "zone": {"id": zone.id, "name": zone.name} if zone else None,
        "primary": contact(session, zone.primary_volunteer_id) if zone else None,
        "general": [
            contact(session, uuid.UUID(ident))
            for ident in (zone.general_volunteer_ids if zone else [])
        ],
    }


@router.post("/assistance", status_code=201)
def create_request(
    event_id: uuid.UUID,
    body: RequestIn,
    principal: Principal = Depends(current_principal),
    session: Session = DbSession,
):
    if principal.actor_type == "VOLUNTEER":
        raise forbidden()
    event = member_event(session, principal, event_id, lock=True)
    if principal.actor_type == "VENDOR":
        if body.vendor_id not in (None, principal.actor_id):
            raise forbidden()
        vendor_id = principal.actor_id
    else:
        if body.vendor_id is None:
            raise ApiError(422, "VALIDATION_ERROR", "vendor_id is required for an organiser.")
        vendor_id = body.vendor_id
    vendor = session.get(Vendor, vendor_id)
    if vendor is None or vendor.event_id != event.id:
        raise not_found()
    request = service.create(session, event, vendor, body, principal)
    return view(session, request, principal)


@router.get("/assistance")
def list_requests(
    event_id: uuid.UUID,
    status: str | None = None,
    principal: Principal = Depends(current_principal),
    session: Session = DbSession,
):
    event = member_event(session, principal, event_id)
    query = select(AssistanceRequest).where(AssistanceRequest.event_id == event.id)
    if principal.actor_type == "VENDOR":
        query = query.where(AssistanceRequest.vendor_id == principal.actor_id)
    elif principal.actor_type == "VOLUNTEER":
        query = query.where(
            AssistanceRequest.id.in_(
                select(ActiveHelperAssignment.assistance_request_id).where(
                    ActiveHelperAssignment.volunteer_id == principal.actor_id,
                    ActiveHelperAssignment.assistance_request_id.is_not(None),
                )
            )
        )
    if status:
        query = query.where(AssistanceRequest.state == status)
    found = session.scalars(query.order_by(AssistanceRequest.created_at, AssistanceRequest.id))
    return {"items": [view(session, r, principal) for r in found], "next_cursor": None}


@router.get("/assistance/{request_id}")
def get_request(
    event_id: uuid.UUID,
    request_id: uuid.UUID,
    principal: Principal = Depends(current_principal),
    session: Session = DbSession,
):
    _, request = scoped(session, principal, event_id, request_id)
    return view(session, request, principal)


@router.patch("/assistance/{request_id}")
def patch_request(
    event_id: uuid.UUID,
    request_id: uuid.UUID,
    body: RequestPatch,
    principal: Principal = Depends(require_organiser),
    session: Session = DbSession,
):
    event, request = scoped(session, principal, event_id, request_id, lock=True)
    service.change(session, event, request, body, principal)
    return view(session, request, principal)


@router.post("/assistance/{request_id}/notes", status_code=201)
def add_note(
    event_id: uuid.UUID,
    request_id: uuid.UUID,
    body: NoteIn,
    principal: Principal = Depends(current_principal),
    session: Session = DbSession,
):
    worker_or_owner(principal)
    event, request = scoped(session, principal, event_id, request_id, lock=True)
    note = service.add_note(session, event, request, body.note, principal)
    return {
        "id": note.id,
        "actor_type": note.actor_type,
        "actor_id": note.actor_id,
        "note": note.note,
        "created_at": note.created_at,
    }


@router.get("/assistance/{request_id}/eligible-volunteers")
def eligible_volunteers(
    event_id: uuid.UUID,
    request_id: uuid.UUID,
    principal: Principal = Depends(require_organiser),
    session: Session = DbSession,
):
    event, request = scoped(session, principal, event_id, request_id)
    vendor = session.get(Vendor, request.vendor_id)
    return {
        "items": [
            {"volunteer_id": v.id, "name": v.name, "zone_role": role}
            for v, role in service.eligible(session, event, vendor)
        ],
        "next_cursor": None,
    }


@router.post("/assistance/{request_id}/assign")
def assign(
    event_id: uuid.UUID,
    request_id: uuid.UUID,
    body: AssignIn,
    principal: Principal = Depends(require_organiser),
    session: Session = DbSession,
):
    event, request = scoped(session, principal, event_id, request_id, lock=True)
    service.assign(session, event, request, body.volunteer_ids, principal)
    return view(session, request, principal)


@router.post("/assistance/{request_id}/auto-assign")
def auto_assign(
    event_id: uuid.UUID,
    request_id: uuid.UUID,
    principal: Principal = Depends(require_organiser),
    session: Session = DbSession,
):
    event, request = scoped(session, principal, event_id, request_id, lock=True)
    service.auto_assign(session, event, request, principal)
    return view(session, request, principal)


@router.post("/assistance/{request_id}/start")
def start(
    event_id: uuid.UUID,
    request_id: uuid.UUID,
    body: StartIn,
    principal: Principal = Depends(current_principal),
    session: Session = DbSession,
):
    worker_or_owner(principal)
    event, request = scoped(session, principal, event_id, request_id, lock=True)
    service.start(session, event, request, principal)
    if body.notes:
        service.add_note(session, event, request, body.notes, principal)
    return view(session, request, principal)


@router.post("/assistance/{request_id}/feedback", status_code=201)
def feedback(
    event_id: uuid.UUID,
    request_id: uuid.UUID,
    body: FeedbackIn,
    principal: Principal = Depends(current_principal),
    session: Session = DbSession,
):
    if principal.actor_type != "VENDOR":
        raise forbidden()
    event, request = scoped(session, principal, event_id, request_id, lock=True)
    vendor = session.get(Vendor, request.vendor_id)
    report = service.feedback(session, event, request, vendor, body.description, principal)
    audit(session, principal, event.id, "assistance.feedback", request.id)
    return {"id": report.id, "assistance_request_id": request.id, "created_at": report.created_at}


@router.post("/assistance/{request_id}/resolve")
def resolve(
    event_id: uuid.UUID,
    request_id: uuid.UUID,
    body: ResolveIn,
    principal: Principal = Depends(current_principal),
    session: Session = DbSession,
):
    worker_or_owner(principal)
    event, request = scoped(session, principal, event_id, request_id, lock=True)
    service.resolve(session, event, request, body.resolution_note, principal)
    return view(session, request, principal)


@router.post("/assistance/{request_id}/unable")
def unable(
    event_id: uuid.UUID,
    request_id: uuid.UUID,
    body: UnableIn,
    principal: Principal = Depends(current_principal),
    session: Session = DbSession,
):
    if principal.actor_type != "VOLUNTEER":
        raise forbidden()
    event, request = scoped(session, principal, event_id, request_id, lock=True)
    service.unable(session, event, request, body.reason, principal)
    return view(session, request, principal)


@router.post("/assistance/{request_id}/requeue")
def requeue(
    event_id: uuid.UUID,
    request_id: uuid.UUID,
    body: RequeueIn,
    principal: Principal = Depends(require_organiser),
    session: Session = DbSession,
):
    event, request = scoped(session, principal, event_id, request_id, lock=True)
    service.requeue(session, event, request, body, principal)
    return view(session, request, principal)


@router.post("/assistance/{request_id}/cancel")
def cancel(
    event_id: uuid.UUID,
    request_id: uuid.UUID,
    body: CancelIn,
    principal: Principal = Depends(current_principal),
    session: Session = DbSession,
):
    if principal.actor_type == "VOLUNTEER":
        raise forbidden()
    event, request = scoped(session, principal, event_id, request_id, lock=True)
    service.cancel(session, event, request, body, principal, principal.actor_type == "VENDOR")
    return view(session, request, principal)
