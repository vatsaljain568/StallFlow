import uuid
from datetime import datetime

from pydantic import AwareDatetime, Field, field_validator, model_validator

from app.core import schemas
from app.modules.venue.schemas import Vehicle, two_decimals

REQUIREMENTS = (
    "required_width_m",
    "required_length_m",
    "requires_electricity",
    "requires_water",
    "vehicle_type",
    "eta_at",
    "unload_min",
    "setup_min",
    "helpers_required",
)
CONTACT = {"contact_name", "contact_phone", "notes"}


class VendorFields(schemas.Request):
    contact_name: str | None = Field(default=None, max_length=120)
    contact_phone: str | None = Field(default=None, max_length=30)
    notes: str = Field(default="", max_length=2000)
    required_width_m: float | None = Field(default=None, gt=0, le=1000)
    required_length_m: float | None = Field(default=None, gt=0, le=1000)
    requires_electricity: bool | None = None
    requires_water: bool | None = None
    vehicle_type: Vehicle | None = None
    eta_at: AwareDatetime | None = None
    unload_min: int | None = Field(default=None, ge=1, le=1440)
    setup_min: int | None = Field(default=None, ge=0, le=1440)
    helpers_required: int | None = Field(default=None, ge=0, le=50)

    @field_validator("required_width_m", "required_length_m")
    @classmethod
    def precision(cls, value):
        return value if value is None else two_decimals(value)


class VendorCreate(VendorFields):
    name: str = Field(min_length=1, max_length=200)
    category: str = Field(min_length=1, max_length=60)


class VendorPatch(VendorFields):
    name: str = Field(default="", min_length=1, max_length=200)
    category: str = Field(default="", min_length=1, max_length=60)
    notes: str = Field(default="", max_length=2000)

    @model_validator(mode="after")
    def no_null_names(self):
        # Requirements may be cleared to null; identity fields may not.
        for field in ("name", "category", "notes"):
            if field in self.model_fields_set and getattr(self, field) is None:
                raise ValueError(f"{field} cannot be null")
        return self


class VendorOut(schemas.Response):
    id: uuid.UUID
    event_id: uuid.UUID
    name: str
    category: str
    contact_name: str | None
    contact_phone: str | None
    notes: str
    required_width_m: float | None
    required_length_m: float | None
    requires_electricity: bool | None
    requires_water: bool | None
    vehicle_type: str | None
    eta_at: datetime | None
    unload_min: int | None
    setup_min: int | None
    helpers_required: int | None
    status: str
    checked_in_at: datetime | None
    ready_at: datetime | None
    allocation_preference: str
    exclusion_reason: str | None
    created_at: datetime
    updated_at: datetime


class Respond(schemas.Request):
    accepted: bool


class Reason(schemas.Request):
    reason: str = Field(min_length=1, max_length=500)


class Reinstate(Reason):
    stall_id: uuid.UUID | None = None
    expected_revision: int


class VolunteerCreate(schemas.Request):
    name: str = Field(min_length=1, max_length=200)
    zone_id: uuid.UUID | None = None
    shift_start_at: AwareDatetime
    shift_end_at: AwareDatetime
    active: bool = True
    contact_phone: str | None = Field(default=None, max_length=30)
    share_contact: bool = False

    @model_validator(mode="after")
    def ordered(self):
        if self.shift_start_at >= self.shift_end_at:
            raise ValueError("shift_start_at must be before shift_end_at")
        return self


class VolunteerPatch(schemas.Request):
    name: str | None = Field(default=None, min_length=1, max_length=200)
    zone_id: uuid.UUID | None = None
    shift_start_at: AwareDatetime | None = None
    shift_end_at: AwareDatetime | None = None
    active: bool | None = None
    contact_phone: str | None = Field(default=None, max_length=30)
    share_contact: bool | None = None


class Availability(schemas.Request):
    available: bool
    until_at: AwareDatetime | None = None
    reason: str | None = Field(default=None, max_length=500)


class VolunteerOut(schemas.Response):
    id: uuid.UUID
    event_id: uuid.UUID
    name: str
    active: bool
    contact_phone: str | None
    share_contact: bool
    zone_id: uuid.UUID | None
    shift_start_at: datetime | None
    shift_end_at: datetime | None
    created_at: datetime
    updated_at: datetime
    available: bool = True
