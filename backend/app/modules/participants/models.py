import uuid
from datetime import datetime

from sqlalchemy import ForeignKey, Numeric
from sqlalchemy.orm import Mapped, mapped_column

from app.core.orm import Base, created, event_key, primary_key, updated

Metres = Numeric(8, 2, asdecimal=False)


class Vendor(Base):
    __tablename__ = "vendors"

    id: Mapped[uuid.UUID] = primary_key()
    event_id: Mapped[uuid.UUID] = event_key()
    name: Mapped[str]
    category: Mapped[str] = mapped_column(default="", server_default="")
    contact_name: Mapped[str | None]
    contact_phone: Mapped[str | None]
    notes: Mapped[str] = mapped_column(default="", server_default="")
    # Requirements stay empty until the organiser or vendor completes them.
    required_width_m: Mapped[float | None] = mapped_column(Metres)
    required_length_m: Mapped[float | None] = mapped_column(Metres)
    requires_electricity: Mapped[bool | None]
    requires_water: Mapped[bool | None]
    vehicle_type: Mapped[str | None]
    eta_at: Mapped[datetime | None]
    unload_min: Mapped[int | None]
    setup_min: Mapped[int | None]
    helpers_required: Mapped[int | None]
    status: Mapped[str] = mapped_column(default="INVITED")
    allocation_preference: Mapped[str] = mapped_column(
        default="STANDARD", server_default="STANDARD"
    )
    excluded_at: Mapped[datetime | None]
    exclusion_reason: Mapped[str | None]
    checked_in_at: Mapped[datetime | None]
    ready_at: Mapped[datetime | None]
    status_updated_at: Mapped[datetime | None]
    created_at: Mapped[datetime] = created()
    updated_at: Mapped[datetime] = updated()


class Volunteer(Base):
    __tablename__ = "volunteers"

    id: Mapped[uuid.UUID] = primary_key()
    event_id: Mapped[uuid.UUID] = event_key()
    name: Mapped[str]
    active: Mapped[bool] = mapped_column(default=True)
    contact_phone: Mapped[str | None]
    share_contact: Mapped[bool] = mapped_column(default=False, server_default="false")
    zone_id: Mapped[uuid.UUID | None] = mapped_column(
        ForeignKey("zones.id", use_alter=True, name="fk_volunteers_zone_id")
    )
    shift_start_at: Mapped[datetime | None]
    shift_end_at: Mapped[datetime | None]
    created_at: Mapped[datetime] = created()
    updated_at: Mapped[datetime] = updated()


class Unavailability(Base):
    """A time a volunteer (or, from Task 6, a bay) cannot be used. Open-ended if no end."""

    __tablename__ = "resource_unavailability"

    id: Mapped[uuid.UUID] = primary_key()
    event_id: Mapped[uuid.UUID] = event_key()
    resource_type: Mapped[str]
    resource_id: Mapped[uuid.UUID]
    start_at: Mapped[datetime]
    end_at: Mapped[datetime | None]
    reason: Mapped[str | None]
    cleared_at: Mapped[datetime | None]
    created_at: Mapped[datetime] = created()
