import uuid
from datetime import datetime

from sqlalchemy import ForeignKey, ForeignKeyConstraint, Index, UniqueConstraint, text
from sqlalchemy.dialects.postgresql import JSONB
from sqlalchemy.orm import Mapped, mapped_column

from app.core.orm import Base, created, event_key, primary_key


class ScheduleVersion(Base):
    __tablename__ = "schedule_versions"
    __table_args__ = (
        UniqueConstraint("event_id", "number"),
        Index(
            "uq_schedule_versions_one_published",
            "event_id",
            unique=True,
            postgresql_where=text("status = 'PUBLISHED'"),
        ),
    )

    id: Mapped[uuid.UUID] = primary_key()
    event_id: Mapped[uuid.UUID] = event_key()
    number: Mapped[int]
    base_revision: Mapped[int]
    kind: Mapped[str]
    status: Mapped[str] = mapped_column(default="PROPOSED")
    solver_status: Mapped[str]
    input_snapshot: Mapped[dict]
    metrics: Mapped[dict]
    created_at: Mapped[datetime] = created()
    published_at: Mapped[datetime | None]


class ScheduleAssignment(Base):
    __tablename__ = "schedule_assignments"
    __table_args__ = (
        UniqueConstraint("schedule_version_id", "vendor_id"),
        ForeignKeyConstraint(
            ["layout_version_id", "bay_id"],
            ["loading_bays.layout_version_id", "loading_bays.id"],
        ),
    )

    id: Mapped[uuid.UUID] = primary_key()
    schedule_version_id: Mapped[uuid.UUID] = mapped_column(
        ForeignKey("schedule_versions.id", ondelete="CASCADE"), index=True
    )
    event_id: Mapped[uuid.UUID] = event_key()
    vendor_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("vendors.id", ondelete="CASCADE"))
    layout_version_id: Mapped[uuid.UUID | None]
    bay_id: Mapped[uuid.UUID | None]
    recommended_arrival_at: Mapped[datetime | None]
    unload_start_at: Mapped[datetime | None]
    unload_end_at: Mapped[datetime | None]
    estimated_ready_at: Mapped[datetime | None]
    classification: Mapped[str]
    reason_codes: Mapped[list] = mapped_column(JSONB)
    validity: Mapped[str] = mapped_column(default="VALID")
    stale_reason: Mapped[str | None]
    acknowledged_at: Mapped[datetime | None]


class ScheduleHelper(Base):
    __tablename__ = "schedule_helpers"

    assignment_id: Mapped[uuid.UUID] = mapped_column(
        ForeignKey("schedule_assignments.id", ondelete="CASCADE"), primary_key=True
    )
    volunteer_id: Mapped[uuid.UUID] = mapped_column(
        ForeignKey("volunteers.id", ondelete="CASCADE"), primary_key=True
    )
    event_id: Mapped[uuid.UUID] = event_key()


class SchedulingJob(Base):
    __tablename__ = "scheduling_jobs"
    __table_args__ = (
        Index(
            "uq_scheduling_jobs_one_pending",
            "event_id",
            "target_revision",
            unique=True,
            postgresql_where=text("status IN ('QUEUED', 'RUNNING')"),
        ),
    )

    id: Mapped[uuid.UUID] = primary_key()
    event_id: Mapped[uuid.UUID] = event_key()
    target_revision: Mapped[int]
    trigger: Mapped[str]
    cause: Mapped[str | None]
    status: Mapped[str] = mapped_column(default="QUEUED")
    attempts: Mapped[int] = mapped_column(default=0)
    lease_until: Mapped[datetime | None]
    error_code: Mapped[str | None]
    proposal_id: Mapped[uuid.UUID | None] = mapped_column(ForeignKey("schedule_versions.id"))
    created_at: Mapped[datetime] = created()
