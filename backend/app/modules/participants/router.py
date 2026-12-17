"""Scoped reads only. Creating and editing participants is Task 4."""

import uuid

from fastapi import APIRouter, Depends
from sqlalchemy.orm import Session

from app.core.errors import ApiError
from app.modules.auth.principal import DbSession, Principal, current_principal
from app.modules.events.access import member_event, not_found
from app.modules.participants.models import Vendor, Volunteer

router = APIRouter(prefix="/events/{event_id}", tags=["participants"])


def scoped(session: Session, principal: Principal, event_id, model, role: str, subject_id):
    member_event(session, principal, event_id)
    if principal.actor_type not in ("ORGANISER", role):
        raise ApiError(403, "FORBIDDEN", "Not available to your role.")
    row = session.get(model, subject_id)
    own = principal.actor_type == "ORGANISER" or principal.actor_id == subject_id
    if row is None or row.event_id != event_id or not own:
        raise not_found()
    return row


@router.get("/vendors/{vendor_id}")
def read_vendor(
    event_id: uuid.UUID,
    vendor_id: uuid.UUID,
    principal: Principal = Depends(current_principal),
    session: Session = DbSession,
):
    row = scoped(session, principal, event_id, Vendor, "VENDOR", vendor_id)
    return {"id": row.id, "event_id": row.event_id, "name": row.name, "status": row.status}


@router.get("/volunteers/{volunteer_id}")
def read_volunteer(
    event_id: uuid.UUID,
    volunteer_id: uuid.UUID,
    principal: Principal = Depends(current_principal),
    session: Session = DbSession,
):
    row = scoped(session, principal, event_id, Volunteer, "VOLUNTEER", volunteer_id)
    return {"id": row.id, "event_id": row.event_id, "name": row.name, "active": row.active}
