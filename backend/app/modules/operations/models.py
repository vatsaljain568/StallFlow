import uuid
from datetime import datetime

from sqlalchemy import CheckConstraint, ForeignKey, ForeignKeyConstraint, Index, text
from sqlalchemy.dialects.postgresql import JSONB
from sqlalchemy.orm import Mapped, mapped_column

from app.core.orm import Base, created, event_key, primary_key

ACTIVE = text("state IN ('CALLED', 'IN_PROGRESS')")


class UnloadingOperation(Base):
    """One actual unloading: called, started, then finished or retracted."""

    __tablename__ = "unloading_operations"
    __table_args__ = (
        ForeignKeyConstraint(
            ["layout_version_id", "bay_id"],
            ["loading_bays.layout_version_id", "loading_bays.id"],
        ),
        Index(
            "uq_unloading_operations_active_bay",
            "layout_version_id",
            "bay_id",
            unique=True,
            postgresql_where=ACTIVE,
        ),
        Index(
            "uq_unloading_operations_active_vendor",
            "vendor_id",
            unique=True,
            postgresql_where=ACTIVE,
        ),
    )

    id: Mapped[uuid.UUID] = primary_key()
    event_id: Mapped[uuid.UUID] = event_key()
    vendor_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("vendors.id", ondelete="CASCADE"))
    layout_version_id: Mapped[uuid.UUID]
    bay_id: Mapped[uuid.UUID]
    schedule_version_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("schedule_versions.id"))
    state: Mapped[str] = mapped_column(default="CALLED")
    called_at: Mapped[datetime]
    actual_start_at: Mapped[datetime | None]
    actual_end_at: Mapped[datetime | None]
    expected_end_at: Mapped[datetime]
    retracted_at: Mapped[datetime | None]
    retract_reason: Mapped[str | None]
    created_at: Mapped[datetime] = created()


class ActiveHelperAssignment(Base):
    """A named helper held for an operation. One unreleased row per helper at a time."""

    __tablename__ = "active_helper_assignments"
    __table_args__ = (
        CheckConstraint(
            "(operation_id IS NULL) <> (assistance_request_id IS NULL)",
            name="ck_active_helper_assignments_one_kind",
        ),
        Index(
            "uq_active_helper_assignments_unreleased",
            "volunteer_id",
            unique=True,
            postgresql_where=text("state <> 'RELEASED'"),
        ),
    )

    id: Mapped[uuid.UUID] = primary_key()
    event_id: Mapped[uuid.UUID] = event_key()
    volunteer_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("volunteers.id", ondelete="CASCADE"))
    operation_id: Mapped[uuid.UUID | None] = mapped_column(
        ForeignKey("unloading_operations.id", ondelete="CASCADE"), index=True
    )
    assistance_request_id: Mapped[uuid.UUID | None] = mapped_column(
        ForeignKey("assistance_requests.id", ondelete="CASCADE"), index=True
    )
    state: Mapped[str] = mapped_column(default="RESERVED")
    created_at: Mapped[datetime] = created()
    released_at: Mapped[datetime | None]


class Disruption(Base):
    __tablename__ = "disruptions"

    id: Mapped[uuid.UUID] = primary_key()
    event_id: Mapped[uuid.UUID] = event_key()
    type: Mapped[str]
    actor_id: Mapped[uuid.UUID]
    target_id: Mapped[uuid.UUID]
    details: Mapped[dict] = mapped_column(JSONB)
    affected_vendor_ids: Mapped[list] = mapped_column(JSONB)
    created_at: Mapped[datetime] = created()


class VendorReport(Base):
    __tablename__ = "vendor_reports"

    id: Mapped[uuid.UUID] = primary_key()
    event_id: Mapped[uuid.UUID] = event_key()
    vendor_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("vendors.id", ondelete="CASCADE"))
    kind: Mapped[str] = mapped_column(default="SETUP_ISSUE", server_default="SETUP_ISSUE")
    assistance_request_id: Mapped[uuid.UUID | None] = mapped_column(
        ForeignKey("assistance_requests.id", ondelete="CASCADE")
    )
    description: Mapped[str]
    created_at: Mapped[datetime] = created()
