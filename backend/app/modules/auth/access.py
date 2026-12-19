"""Ending what participants were given."""

from sqlalchemy import update
from sqlalchemy.orm import Session

from app.core.orm import now
from app.modules.auth.models import Invitation, ParticipantSession


def end_participant_access(session: Session, event_id) -> None:
    """A closed event keeps no vendor or volunteer session, and no link that could start one."""
    for model in (Invitation, ParticipantSession):
        session.execute(
            update(model)
            .where(model.event_id == event_id, model.revoked_at.is_(None))
            .values(revoked_at=now())
        )
