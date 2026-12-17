import uuid
from datetime import datetime

from sqlalchemy import BigInteger, CheckConstraint, ForeignKey
from sqlalchemy.orm import Mapped, mapped_column

from app.common.orm import Base, created, primary_key, updated

STAGES = ("DRAFT", "ONBOARDING", "ALLOCATION_FINALIZED", "SETUP_ACTIVE", "OPEN", "CLOSED")


class Event(Base):
    __tablename__ = "events"
    __table_args__ = (
        CheckConstraint(
            "setup_start_at < load_in_end_at AND load_in_end_at <= opening_at "
            "AND opening_at < end_at",
            name="time_order",
        ),
        CheckConstraint("base_fee_paise >= 0 AND arrival_buffer_min >= 0", name="non_negative"),
        CheckConstraint(f"stage IN {STAGES}", name="stage"),
    )

    id: Mapped[uuid.UUID] = primary_key()
    owner_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("users.id"), index=True)
    name: Mapped[str]
    location: Mapped[str]
    timezone: Mapped[str]
    setup_start_at: Mapped[datetime]
    load_in_end_at: Mapped[datetime]
    opening_at: Mapped[datetime]
    end_at: Mapped[datetime]
    actual_opened_at: Mapped[datetime | None]
    base_fee_paise: Mapped[int] = mapped_column(BigInteger)
    arrival_buffer_min: Mapped[int]
    stage: Mapped[str] = mapped_column(default="DRAFT")
    planning_revision: Mapped[int] = mapped_column(default=1)
    is_synthetic: Mapped[bool] = mapped_column(default=False)
    created_at: Mapped[datetime] = created()
    updated_at: Mapped[datetime] = updated()
