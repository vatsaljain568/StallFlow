import uuid
from datetime import datetime

from sqlalchemy import BigInteger, ForeignKey, ForeignKeyConstraint, Index, text
from sqlalchemy.orm import Mapped, mapped_column

from app.core.orm import Base, created, event_key, primary_key


class AllocationCandidate(Base):
    """An immutable preview. Finalising it commits exactly what was shown."""

    __tablename__ = "allocation_candidates"

    id: Mapped[uuid.UUID] = primary_key()
    event_id: Mapped[uuid.UUID] = event_key()
    base_revision: Mapped[int]
    seed: Mapped[int] = mapped_column(BigInteger)
    result: Mapped[dict]
    expires_at: Mapped[datetime]
    created_at: Mapped[datetime] = created()


def one_active(column: str) -> Index:
    return Index(
        f"uq_stall_allocations_active_{column}",
        "event_id",
        column,
        unique=True,
        postgresql_where=text("status <> 'RELEASED'"),
    )


class StallAllocation(Base):
    __tablename__ = "stall_allocations"
    __table_args__ = (
        ForeignKeyConstraint(
            ["layout_version_id", "stall_id"], ["stalls.layout_version_id", "stalls.id"]
        ),
        one_active("stall_id"),
        one_active("vendor_id"),
    )

    id: Mapped[uuid.UUID] = primary_key()
    event_id: Mapped[uuid.UUID] = event_key()
    vendor_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("vendors.id", ondelete="CASCADE"))
    layout_version_id: Mapped[uuid.UUID]
    stall_id: Mapped[uuid.UUID]
    source: Mapped[str]
    status: Mapped[str] = mapped_column(default="CONFIRMED")
    premium_paise: Mapped[int] = mapped_column(BigInteger, default=0)
    bid_id: Mapped[uuid.UUID | None]
    created_at: Mapped[datetime] = created()
    released_at: Mapped[datetime | None]
