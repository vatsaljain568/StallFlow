"""The editable layout document. Malformed input is rejected; geometry problems are reported."""

import uuid
from typing import Literal

from pydantic import AwareDatetime, Field, field_validator, model_validator

from app.core import schemas

Kind = Literal[
    "STALL",
    "LOADING_BAY",
    "ENTRANCE",
    "EXIT",
    "WAITING_AREA",
    "FOOD_COURT",
    "VOLUNTEER_HQ",
    "WALKWAY",
    "OBSTACLE",
]
Vehicle = Literal["CAR", "VAN", "SMALL_TRUCK", "LARGE_TRUCK", "HAND_CARRY"]


class StallProperties(schemas.Request):
    stall_class: Literal["STANDARD", "PREMIUM", "RESERVED"] = "STANDARD"
    electricity: bool = False
    water: bool = False
    allowed_categories: list[str] = Field(default_factory=list, max_length=50)
    min_bid_paise: int | None = Field(default=None, ge=0, le=10**12)

    @model_validator(mode="after")
    def bid_only_for_premium(self):
        if self.min_bid_paise is not None and self.stall_class != "PREMIUM":
            raise ValueError("min_bid_paise is only allowed on PREMIUM stalls")
        return self


class BayProperties(schemas.Request):
    allowed_vehicle_types: list[Vehicle] = Field(min_length=1)
    active: bool = True
    availability_start_at: AwareDatetime | None = None
    availability_end_at: AwareDatetime | None = None

    @model_validator(mode="after")
    def ordered(self):
        start, end = self.availability_start_at, self.availability_end_at
        if start and end and start >= end:
            raise ValueError("availability_start_at must be before availability_end_at")
        return self


class NoProperties(schemas.Request):
    pass


PROPERTIES = {"STALL": StallProperties, "LOADING_BAY": BayProperties}


def two_decimals(value: float) -> float:
    if round(value, 2) != value:
        raise ValueError("use at most 2 decimal places (0.01 m)")
    return value


class Element(schemas.Request):
    id: uuid.UUID = Field(default_factory=uuid.uuid4)
    kind: Kind
    code: str | None = Field(default=None, min_length=1, max_length=40)
    x_m: float = Field(ge=-10000, le=10000)
    y_m: float = Field(ge=-10000, le=10000)
    width_m: float = Field(ge=-10000, le=10000)
    height_m: float = Field(ge=-10000, le=10000)
    rotation_deg: float = Field(default=0, ge=0, lt=360)  # turns clockwise about the centre
    zone_id: uuid.UUID | None = None
    properties: dict = Field(default_factory=dict)

    _precision = field_validator("x_m", "y_m", "width_m", "height_m", "rotation_deg")(two_decimals)

    @model_validator(mode="after")
    def typed_properties(self):
        model = PROPERTIES.get(self.kind, NoProperties)
        self.properties = model.model_validate(self.properties).model_dump(mode="json")
        if self.kind in PROPERTIES and not self.code:
            raise ValueError(f"{self.kind} elements need a code")
        return self


class LayoutDocument(schemas.Request):
    width_m: float = Field(gt=0, le=10000)
    height_m: float = Field(gt=0, le=10000)
    grid_increment_m: float | None = Field(default=None, gt=0, le=100)
    elements: list[Element] = Field(max_length=1000)

    _precision = field_validator("width_m", "height_m")(two_decimals)

    @model_validator(mode="after")
    def unique_ids(self):
        if len({element.id for element in self.elements}) != len(self.elements):
            raise ValueError("element ids must be unique")
        return self


class DraftSave(LayoutDocument):
    expected_draft_revision: int = Field(ge=0)


class PublishIn(schemas.Request):
    expected_draft_revision: int
    expected_revision: int


class BayHours(schemas.Request):
    availability_start_at: AwareDatetime | None = None
    availability_end_at: AwareDatetime | None = None
    expected_revision: int


class ZoneCreate(schemas.Request):
    name: str = Field(min_length=1, max_length=100)
    primary_volunteer_id: uuid.UUID | None = None
    general_volunteer_ids: list[uuid.UUID] = Field(default_factory=list, max_length=100)


class ZonePatch(schemas.Request):
    name: str | None = Field(default=None, min_length=1, max_length=100)
    primary_volunteer_id: uuid.UUID | None = None
    general_volunteer_ids: list[uuid.UUID] | None = Field(default=None, max_length=100)
