"""Minimal participant rows for invitations and access scope. Task 4 adds onboarding fields."""

import uuid
from datetime import datetime

from sqlalchemy.orm import Mapped, mapped_column

from app.common.orm import Base, created, event_key, primary_key


class Vendor(Base):
    __tablename__ = "vendors"

    id: Mapped[uuid.UUID] = primary_key()
    event_id: Mapped[uuid.UUID] = event_key()
    name: Mapped[str]
    status: Mapped[str] = mapped_column(default="INVITED")
    created_at: Mapped[datetime] = created()


class Volunteer(Base):
    __tablename__ = "volunteers"

    id: Mapped[uuid.UUID] = primary_key()
    event_id: Mapped[uuid.UUID] = event_key()
    name: Mapped[str]
    active: Mapped[bool] = mapped_column(default=True)
    created_at: Mapped[datetime] = created()
