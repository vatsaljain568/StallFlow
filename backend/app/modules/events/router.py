import uuid

from fastapi import APIRouter, Depends
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.core.errors import ApiError
from app.core.orm import audit, now
from app.modules.assistance.service import close_out, in_progress_count
from app.modules.auth.access import end_participant_access
from app.modules.auth.principal import DbSession, Principal, current_principal, require_organiser
from app.modules.events.access import member_event, owned_event, require_revision
from app.modules.events.models import Event
from app.modules.events.schemas import (
    EventCreate,
    EventOut,
    EventPatch,
    ParticipantEventOut,
    TransitionIn,
    check_order,
)
from app.modules.operations.service import unfinished_unloading
from app.modules.scheduling.snapshot import published_plan

router = APIRouter(prefix="/events", tags=["events"])

PLAN_FIELDS = {
    "setup_start_at",
    "load_in_end_at",
    "opening_at",
    "end_at",
    "arrival_buffer_min",
}
FROZEN_AFTER_ALLOCATION = {"setup_start_at", "load_in_end_at", "opening_at"}
PREVIOUS_STAGE = {
    "ONBOARDING": "DRAFT",
    "SETUP_ACTIVE": "ALLOCATION_FINALIZED",
    "OPEN": "SETUP_ACTIVE",
    "CLOSED": "OPEN",
}


@router.post("", status_code=201)
def create_event(
    body: EventCreate,
    principal: Principal = Depends(require_organiser),
    session: Session = DbSession,
) -> EventOut:
    event = Event(id=uuid.uuid4(), owner_id=principal.actor_id, **body.model_dump())
    session.add(event)
    session.flush()
    audit(session, principal, event.id, "event.created", event.id)
    return EventOut.model_validate(event)


@router.get("")
def list_events(principal: Principal = Depends(require_organiser), session: Session = DbSession):
    rows = session.scalars(
        select(Event)
        .where(Event.owner_id == principal.actor_id)
        .order_by(Event.setup_start_at.desc())
    )
    return {"items": [EventOut.model_validate(row) for row in rows], "next_cursor": None}


@router.get("/{event_id}")
def read_event(
    event_id: uuid.UUID,
    principal: Principal = Depends(current_principal),
    session: Session = DbSession,
) -> EventOut | ParticipantEventOut:
    event = member_event(session, principal, event_id)
    view = EventOut if principal.actor_type == "ORGANISER" else ParticipantEventOut
    return view.model_validate(event)


@router.patch("/{event_id}")
def update_event(
    event_id: uuid.UUID,
    body: EventPatch,
    principal: Principal = Depends(require_organiser),
    session: Session = DbSession,
) -> EventOut:
    event = owned_event(session, principal, event_id, lock=True)
    if event.stage == "CLOSED":
        raise ApiError(409, "INVALID_TRANSITION", "A closed event cannot be changed.")
    changes = body.model_dump(exclude_unset=True, exclude={"expected_revision"})
    if any(value is None for value in changes.values()):
        raise ApiError(422, "VALIDATION_ERROR", "Fields cannot be set to null.")
    changes = {k: v for k, v in changes.items() if getattr(event, k) != v}
    if event.stage not in ("DRAFT", "ONBOARDING") and FROZEN_AFTER_ALLOCATION & changes.keys():
        raise ApiError(
            409, "INVALID_TRANSITION", "Change deadlines through a DEADLINE_CHANGED disruption."
        )
    plan_change = bool(PLAN_FIELDS & changes.keys())
    if plan_change and body.expected_revision is None:
        raise ApiError(422, "VALIDATION_ERROR", "expected_revision is required for time changes.")
    if body.expected_revision is not None:
        require_revision(event, body.expected_revision)
    for field, value in changes.items():
        setattr(event, field, value)
    try:
        check_order(event.setup_start_at, event.load_in_end_at, event.opening_at, event.end_at)
    except ValueError as error:
        raise ApiError(422, "VALIDATION_ERROR", str(error)) from error
    if plan_change:
        event.planning_revision += 1
    if changes:
        session.flush()
        audit(session, principal, event.id, "event.updated", event.id, fields=sorted(changes))
    return EventOut.model_validate(event)


def blockers(session: Session, event: Event, target: str) -> list[str]:
    if event.stage != PREVIOUS_STAGE[target]:
        return [f"The event must be {PREVIOUS_STAGE[target]}; it is {event.stage}."]
    if target == "SETUP_ACTIVE" and not published_plan(session, event.id):
        return ["A published schedule is required."]
    if target == "CLOSED" and (open_work := unfinished_unloading(session, event)):
        return [f"{open_work} unloading still called or in progress; finish or retract it."]
    if target == "CLOSED" and (working := in_progress_count(session, event)):
        return [f"{working} assistance request(s) in progress; resolve or requeue them first."]
    return []


@router.post("/{event_id}/transition")
def transition(
    event_id: uuid.UUID,
    body: TransitionIn,
    principal: Principal = Depends(require_organiser),
    session: Session = DbSession,
) -> EventOut:
    event = owned_event(session, principal, event_id, lock=True)
    require_revision(event, body.expected_revision)
    problems = blockers(session, event, body.target_stage)
    if problems:
        raise ApiError(
            409, "INVALID_TRANSITION", "That stage change is not allowed.", {"blockers": problems}
        )
    event.stage = body.target_stage
    if event.stage == "OPEN":
        event.actual_opened_at = now()
    if event.stage == "CLOSED":
        close_out(session, event, principal)
        end_participant_access(session, event.id)
    session.flush()
    audit(
        session,
        principal,
        event.id,
        "event.transitioned",
        event.id,
        stage=event.stage,
        reason=body.reason,
    )
    return EventOut.model_validate(event)
