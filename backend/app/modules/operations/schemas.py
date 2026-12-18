import uuid
from typing import Literal

from pydantic import AwareDatetime, Field

from app.core import schemas
from app.modules.venue.schemas import Vehicle


class EtaIn(schemas.Request):
    eta_at: AwareDatetime
    reason: str | None = Field(default=None, max_length=500)


class Notes(schemas.Request):
    notes: str | None = Field(default=None, max_length=1000)


class CallIn(schemas.Request):
    schedule_id: uuid.UUID


class Retract(schemas.Request):
    reason: str = Field(min_length=1, max_length=500)


class OperationRef(schemas.Request):
    operation_id: uuid.UUID


class Correction(schemas.Request):
    checked_in_at: AwareDatetime | None = None
    unload_start_at: AwareDatetime | None = None
    unload_end_at: AwareDatetime | None = None
    ready_at: AwareDatetime | None = None
    reason: str = Field(min_length=1, max_length=500)


class DisruptionIn(schemas.Request):
    type: Literal[
        "BAY_CLOSED", "BAY_REOPENED", "UNLOAD_OVERRUN", "DEADLINE_CHANGED", "REQUIREMENT_CORRECTION"
    ]
    target_id: uuid.UUID
    details: dict = Field(default_factory=dict)
    expected_revision: int


class ClosureDetails(schemas.Request):
    reason: str = Field(default="", max_length=500)
    until_at: AwareDatetime | None = None


class OverrunDetails(schemas.Request):
    expected_end_at: AwareDatetime


class DeadlineDetails(schemas.Request):
    setup_start_at: AwareDatetime | None = None
    load_in_end_at: AwareDatetime | None = None
    opening_at: AwareDatetime | None = None


class RequirementDetails(schemas.Request):
    unload_min: int | None = Field(default=None, ge=1, le=1440)
    setup_min: int | None = Field(default=None, ge=0, le=1440)
    helpers_required: int | None = Field(default=None, ge=0, le=50)
    vehicle_type: Vehicle | None = None
    requires_electricity: bool | None = None
    requires_water: bool | None = None


class IssueIn(schemas.Request):
    description: str = Field(min_length=1, max_length=2000)
