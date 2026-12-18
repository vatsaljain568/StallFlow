import uuid
from datetime import datetime

from sqlalchemy import ForeignKey
from sqlalchemy.orm import Mapped, mapped_column

from app.core.orm import Base, created, event_key, primary_key, updated


class AssistanceRequest(Base):
    """A vendor's request for help during the event: OPEN, ASSIGNED, IN_PROGRESS, then closed."""

    __tablename__ = "assistance_requests"

    id: Mapped[uuid.UUID] = primary_key()
    event_id: Mapped[uuid.UUID] = event_key()
    vendor_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("vendors.id", ondelete="CASCADE"))
    category: Mapped[str]
    description: Mapped[str]
    priority: Mapped[str]
    requested_helpers: Mapped[int]
    state: Mapped[str] = mapped_column(default="OPEN")
    queue_reason: Mapped[str | None]
    resolution_note: Mapped[str | None]
    cancel_reason: Mapped[str | None]
    created_at: Mapped[datetime] = created()
    updated_at: Mapped[datetime] = updated()
    started_at: Mapped[datetime | None]
    resolved_at: Mapped[datetime | None]
    cancelled_at: Mapped[datetime | None]


class AssistanceNote(Base):
    """Append-only notes, seen by the organiser and the assigned helpers."""

    __tablename__ = "assistance_notes"

    id: Mapped[uuid.UUID] = primary_key()
    event_id: Mapped[uuid.UUID] = event_key()
    assistance_request_id: Mapped[uuid.UUID] = mapped_column(
        ForeignKey("assistance_requests.id", ondelete="CASCADE"), index=True
    )
    actor_type: Mapped[str]
    actor_id: Mapped[uuid.UUID]
    note: Mapped[str]
    created_at: Mapped[datetime] = created()
