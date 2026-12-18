"""Live updates by polling: one cheap question, "has anything changed since I last looked?"."""

import hashlib
import uuid

from fastapi import APIRouter, Depends
from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app.core.orm import AuditEvent, now
from app.modules.analytics.models import BenchmarkRun
from app.modules.auth.principal import DbSession, Principal, current_principal
from app.modules.events.access import member_event
from app.modules.notifications.models import Notification
from app.modules.scheduling.models import SchedulingJob
from app.modules.scheduling.snapshot import published_plan

router = APIRouter(prefix="/events/{event_id}", tags=["updates"])
POLL_AFTER_SECONDS = 5


@router.get("/updates")
def read_updates(
    event_id: uuid.UUID,
    since: str | None = None,
    principal: Principal = Depends(current_principal),
    session: Session = DbSession,
):
    """The cursor is opaque. When `changed` is true the client reloads what is on screen."""
    event = member_event(session, principal, event_id)
    plan = published_plan(session, event_id)
    mine = (
        Notification.event_id == event_id,
        Notification.subject_type == principal.actor_type,
        Notification.subject_id == principal.actor_id,
    )
    total, unread = session.execute(
        select(func.count(), func.count().filter(Notification.read_at.is_(None))).where(*mine)
    ).one()
    # Every change by a person is audited; worker results show up as job and run states.
    recorded = session.scalar(
        select(func.count()).select_from(AuditEvent).where(AuditEvent.event_id == event_id)
    )
    work = [
        sorted(
            session.execute(select(model.id, model.status).where(model.event_id == event_id)).all()
        )
        for model in (SchedulingJob, BenchmarkRun)
    ]
    state = (event.planning_revision, event.stage, plan and plan.id, total, unread, recorded, work)
    cursor = hashlib.sha256(repr(state).encode()).hexdigest()[:24]
    return {
        "cursor": cursor,
        "changed": cursor != since,
        "planning_revision": event.planning_revision,
        "stage": event.stage,
        "published_schedule_id": plan.id if plan else None,
        "unread_notifications": unread,
        "server_time": now(),
        "poll_after_seconds": POLL_AFTER_SECONDS,
    }
