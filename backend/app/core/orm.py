import uuid
from datetime import UTC, datetime

from sqlalchemy import DateTime, ForeignKey, MetaData, func
from sqlalchemy.dialects.postgresql import JSONB
from sqlalchemy.orm import DeclarativeBase, Mapped, Session, mapped_column


class Base(DeclarativeBase):
    metadata = MetaData(
        naming_convention={
            "pk": "pk_%(table_name)s",
            "fk": "fk_%(table_name)s_%(column_0_name)s",
            "uq": "uq_%(table_name)s_%(column_0_name)s",
            "ix": "ix_%(table_name)s_%(column_0_name)s",
            "ck": "ck_%(table_name)s_%(constraint_name)s",
        }
    )
    type_annotation_map = {datetime: DateTime(timezone=True), dict: JSONB}


def now() -> datetime:
    return datetime.now(UTC)


def primary_key() -> Mapped[uuid.UUID]:
    return mapped_column(primary_key=True, default=uuid.uuid4)


def event_key() -> Mapped[uuid.UUID]:
    return mapped_column(ForeignKey("events.id", ondelete="CASCADE"), index=True)


def created() -> Mapped[datetime]:
    return mapped_column(server_default=func.now(), default=now)


def updated() -> Mapped[datetime]:
    return mapped_column(server_default=func.now(), default=now, onupdate=now)


class AuditEvent(Base):
    __tablename__ = "audit_events"

    id: Mapped[uuid.UUID] = primary_key()
    event_id: Mapped[uuid.UUID] = event_key()
    actor_type: Mapped[str]
    actor_id: Mapped[uuid.UUID]
    action: Mapped[str]
    entity_id: Mapped[uuid.UUID | None]
    meta: Mapped[dict] = mapped_column(default=dict)
    created_at: Mapped[datetime] = created()


def audit(
    session: Session, principal, event_id: uuid.UUID, action: str, entity_id=None, **meta
) -> None:
    """Record who did what. Callers must never pass tokens or contact details."""
    session.add(
        AuditEvent(
            event_id=event_id,
            actor_type=principal.actor_type,
            actor_id=principal.actor_id,
            action=action,
            entity_id=entity_id,
            meta=meta,
        )
    )
