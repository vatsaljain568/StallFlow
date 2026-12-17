"""Event scope checks. Unrelated events are always reported as not found."""

import uuid

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.core.errors import ApiError
from app.modules.auth.principal import Principal
from app.modules.events.models import Event


def not_found() -> ApiError:
    return ApiError(404, "NOT_FOUND", "Not found.")


def member_event(
    session: Session, principal: Principal, event_id: uuid.UUID, lock: bool = False
) -> Event:
    query = select(Event).where(Event.id == event_id)
    if principal.actor_type == "ORGANISER":
        query = query.where(Event.owner_id == principal.actor_id)
    elif principal.event_id != event_id:
        raise not_found()
    event = session.scalar(query.with_for_update() if lock else query)
    if event is None:
        raise not_found()
    return event


def owned_event(
    session: Session, principal: Principal, event_id: uuid.UUID, lock: bool = False
) -> Event:
    event = member_event(session, principal, event_id, lock)
    if principal.actor_type != "ORGANISER":
        raise ApiError(403, "FORBIDDEN", "Only the organiser can do this.")
    return event


def require_revision(event: Event, expected: int | None) -> None:
    if expected != event.planning_revision:
        raise ApiError(
            409,
            "STALE_REVISION",
            "The event changed; reload and try again.",
            {"current_revision": event.planning_revision},
        )


def require_stage(event: Event, *stages: str) -> None:
    if event.stage not in stages:
        raise ApiError(409, "INVALID_TRANSITION", f"Not allowed while the event is {event.stage}.")
