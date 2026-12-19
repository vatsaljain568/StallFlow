import uuid
from datetime import datetime

from sqlalchemy import (
    BigInteger,
    ForeignKey,
    ForeignKeyConstraint,
    Index,
    Numeric,
    UniqueConstraint,
    text,
)
from sqlalchemy.dialects.postgresql import JSONB
from sqlalchemy.orm import Mapped, mapped_column

from app.core.orm import Base, created, event_key, primary_key, updated


class Zone(Base):
    __tablename__ = "zones"

    id: Mapped[uuid.UUID] = primary_key()
    event_id: Mapped[uuid.UUID] = event_key()
    name: Mapped[str]
    primary_volunteer_id: Mapped[uuid.UUID | None] = mapped_column(ForeignKey("volunteers.id"))
    # Volunteer ids as text; checked against the event when the zone is saved.
    general_volunteer_ids: Mapped[list] = mapped_column(JSONB, default=list)
    created_at: Mapped[datetime] = created()
    updated_at: Mapped[datetime] = updated()


def only_one(status: str) -> Index:
    return Index(
        f"uq_venue_layouts_one_{status.lower()}",
        "event_id",
        unique=True,
        postgresql_where=text(f"status = '{status}'"),
    )


class VenueLayout(Base):
    __tablename__ = "venue_layouts"
    __table_args__ = (
        UniqueConstraint("event_id", "version"),
        only_one("DRAFT"),
        only_one("PUBLISHED"),
    )

    id: Mapped[uuid.UUID] = primary_key()
    event_id: Mapped[uuid.UUID] = event_key()
    version: Mapped[int]
    draft_revision: Mapped[int]
    status: Mapped[str]
    width_m: Mapped[float] = mapped_column(Numeric(8, 2, asdecimal=False))
    height_m: Mapped[float] = mapped_column(Numeric(8, 2, asdecimal=False))
    grid_increment_m: Mapped[float | None] = mapped_column(Numeric(8, 2, asdecimal=False))
    geometry: Mapped[list] = mapped_column(JSONB)
    validation_issues: Mapped[list] = mapped_column(JSONB)
    created_at: Mapped[datetime] = created()
    updated_at: Mapped[datetime] = updated()


def layout_key() -> Mapped[uuid.UUID]:
    return mapped_column(ForeignKey("venue_layouts.id", ondelete="CASCADE"), primary_key=True)


class Stall(Base):
    __tablename__ = "stalls"
    __table_args__ = (
        UniqueConstraint("layout_version_id", "code"),
        ForeignKeyConstraint(["zone_id"], ["zones.id"]),
    )

    layout_version_id: Mapped[uuid.UUID] = layout_key()
    id: Mapped[uuid.UUID] = mapped_column(primary_key=True)
    event_id: Mapped[uuid.UUID] = event_key()
    code: Mapped[str]
    width_m: Mapped[float] = mapped_column(Numeric(8, 2, asdecimal=False))
    length_m: Mapped[float] = mapped_column(Numeric(8, 2, asdecimal=False))
    electricity: Mapped[bool]
    water: Mapped[bool]
    allowed_categories: Mapped[list] = mapped_column(JSONB)
    stall_class: Mapped[str]
    min_bid_paise: Mapped[int | None] = mapped_column(BigInteger)
    zone_id: Mapped[uuid.UUID | None]


class LoadingBay(Base):
    __tablename__ = "loading_bays"
    __table_args__ = (
        UniqueConstraint("layout_version_id", "code"),
        ForeignKeyConstraint(["zone_id"], ["zones.id"]),
    )

    layout_version_id: Mapped[uuid.UUID] = layout_key()
    id: Mapped[uuid.UUID] = mapped_column(primary_key=True)
    event_id: Mapped[uuid.UUID] = event_key()
    code: Mapped[str]
    allowed_vehicle_types: Mapped[list] = mapped_column(JSONB)
    availability_start_at: Mapped[datetime | None]
    availability_end_at: Mapped[datetime | None]
    active: Mapped[bool]
    zone_id: Mapped[uuid.UUID | None]


class VenueTemplate(Base):
    """A saved layout an organiser can reuse. It holds no zone or event references."""

    __tablename__ = "venue_templates"
    __table_args__ = (
        Index("uq_venue_templates_owner_name", "owner_id", text("lower(name)"), unique=True),
    )

    id: Mapped[uuid.UUID] = primary_key()
    owner_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("users.id"), index=True)
    name: Mapped[str]
    width_m: Mapped[float] = mapped_column(Numeric(8, 2, asdecimal=False))
    height_m: Mapped[float] = mapped_column(Numeric(8, 2, asdecimal=False))
    grid_increment_m: Mapped[float | None] = mapped_column(Numeric(8, 2, asdecimal=False))
    geometry: Mapped[list] = mapped_column(JSONB)
    created_at: Mapped[datetime] = created()
