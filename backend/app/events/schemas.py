import uuid
from datetime import datetime
from typing import Literal
from zoneinfo import ZoneInfo

from pydantic import AwareDatetime, Field, field_validator, model_validator

from app.common import schemas

Name = Field(min_length=1, max_length=200)
Money = Field(ge=0, le=10**12)
Minutes = Field(ge=0, le=1440)


def check_timezone(value: str) -> str:
    try:
        ZoneInfo(value)
    except Exception as error:
        raise ValueError("unknown IANA timezone") from error
    return value


def check_order(setup_start_at, load_in_end_at, opening_at, end_at) -> None:
    if not setup_start_at < load_in_end_at <= opening_at < end_at:
        raise ValueError("require setup_start_at < load_in_end_at <= opening_at < end_at")


class EventCreate(schemas.Request):
    name: str = Name
    location: str = Name
    timezone: str = "Asia/Kolkata"
    setup_start_at: AwareDatetime
    load_in_end_at: AwareDatetime | None = None
    opening_at: AwareDatetime
    end_at: AwareDatetime
    base_fee_paise: int = Money
    arrival_buffer_min: int = Field(default=5, ge=0, le=1440)
    is_synthetic: bool = False

    _timezone = field_validator("timezone")(check_timezone)

    @model_validator(mode="after")
    def ordered(self):
        self.load_in_end_at = self.load_in_end_at or self.opening_at
        check_order(self.setup_start_at, self.load_in_end_at, self.opening_at, self.end_at)
        return self


class EventPatch(schemas.Request):
    expected_revision: int | None = None
    name: str | None = Field(default=None, min_length=1, max_length=200)
    location: str | None = Field(default=None, min_length=1, max_length=200)
    timezone: str | None = None
    setup_start_at: AwareDatetime | None = None
    load_in_end_at: AwareDatetime | None = None
    opening_at: AwareDatetime | None = None
    end_at: AwareDatetime | None = None
    base_fee_paise: int | None = Field(default=None, ge=0, le=10**12)
    arrival_buffer_min: int | None = Field(default=None, ge=0, le=1440)

    @field_validator("timezone")
    @classmethod
    def known_timezone(cls, value):
        return value if value is None else check_timezone(value)


class TransitionIn(schemas.Request):
    target_stage: Literal["ONBOARDING", "SETUP_ACTIVE", "OPEN", "CLOSED"]
    expected_revision: int
    reason: str | None = Field(default=None, max_length=500)


class ParticipantEventOut(schemas.Response):
    id: uuid.UUID
    name: str
    location: str
    timezone: str
    setup_start_at: datetime
    load_in_end_at: datetime
    opening_at: datetime
    end_at: datetime
    actual_opened_at: datetime | None
    base_fee_paise: int
    stage: str


class EventOut(ParticipantEventOut):
    arrival_buffer_min: int
    planning_revision: int
    is_synthetic: bool
    created_at: datetime
    updated_at: datetime
