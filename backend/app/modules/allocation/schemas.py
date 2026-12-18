import uuid
from typing import Literal

from pydantic import Field

from app.core import schemas


class Preference(schemas.Request):
    preference: Literal["STANDARD", "PREMIUM"]


class Pin(schemas.Request):
    vendor_id: uuid.UUID
    stall_id: uuid.UUID
    source: Literal["STANDARD", "RESERVED"]


class PreviewIn(schemas.Request):
    expected_revision: int
    seed: int | None = Field(default=None, ge=0, le=2**62)
    pins: list[Pin] = Field(default_factory=list, max_length=1000)


class Exclusion(schemas.Request):
    vendor_id: uuid.UUID
    reason: str = Field(min_length=1, max_length=500)


class FinalizeIn(schemas.Request):
    candidate_id: uuid.UUID
    expected_revision: int
    excluded_vendors: list[Exclusion] = Field(default_factory=list, max_length=1000)
