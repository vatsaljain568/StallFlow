import uuid

from fastapi import APIRouter, Depends
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.core.orm import now
from app.modules.auth.principal import DbSession, Principal, current_principal
from app.modules.events.access import member_event, not_found
from app.modules.notifications.models import Notification

router = APIRouter(prefix="/events/{event_id}/notifications", tags=["notifications"])


def view(note: Notification) -> dict:
    return {
        "id": note.id,
        "event_id": note.event_id,
        "kind": note.kind,
        "payload": note.payload,
        "created_at": note.created_at,
        "read_at": note.read_at,
    }


def mine(principal: Principal, event_id):
    return (
        Notification.event_id == event_id,
        Notification.subject_type == principal.actor_type,
        Notification.subject_id == principal.actor_id,
    )


@router.get("")
def list_notifications(
    event_id: uuid.UUID,
    principal: Principal = Depends(current_principal),
    session: Session = DbSession,
):
    member_event(session, principal, event_id)
    rows = session.scalars(
        select(Notification)
        .where(*mine(principal, event_id))
        .order_by(Notification.created_at.desc())
        .limit(200)
    )
    return {"items": [view(row) for row in rows], "next_cursor": None}


@router.post("/{notification_id}/read")
def read_notification(
    event_id: uuid.UUID,
    notification_id: uuid.UUID,
    principal: Principal = Depends(current_principal),
    session: Session = DbSession,
):
    member_event(session, principal, event_id)
    note = session.scalar(
        select(Notification).where(Notification.id == notification_id, *mine(principal, event_id))
    )
    if note is None:
        raise not_found()
    note.read_at = note.read_at or now()
    return view(note)
