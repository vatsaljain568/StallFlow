import uuid
from datetime import datetime

from sqlalchemy.orm import Mapped, mapped_column

from app.common.orm import Base, created, event_key, primary_key


class User(Base):
    __tablename__ = "users"

    id: Mapped[uuid.UUID] = primary_key()
    cognito_sub: Mapped[str] = mapped_column(unique=True)
    display_name: Mapped[str | None]
    created_at: Mapped[datetime] = created()


class Invitation(Base):
    __tablename__ = "invitations"

    id: Mapped[uuid.UUID] = primary_key()
    event_id: Mapped[uuid.UUID] = event_key()
    subject_type: Mapped[str]
    subject_id: Mapped[uuid.UUID]
    token_hash: Mapped[str] = mapped_column(unique=True)
    expires_at: Mapped[datetime]
    redeemed_at: Mapped[datetime | None]
    revoked_at: Mapped[datetime | None]
    created_at: Mapped[datetime] = created()


class ParticipantSession(Base):
    __tablename__ = "participant_sessions"

    id: Mapped[uuid.UUID] = primary_key()
    event_id: Mapped[uuid.UUID] = event_key()
    subject_type: Mapped[str]
    subject_id: Mapped[uuid.UUID]
    session_hash: Mapped[str] = mapped_column(unique=True)
    expires_at: Mapped[datetime]
    revoked_at: Mapped[datetime | None]
    created_at: Mapped[datetime] = created()
