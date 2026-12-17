import uuid
from typing import Literal

from pydantic import AwareDatetime, Field

from app.core import schemas


class GenerateIn(schemas.Request):
    expected_revision: int
    kind: Literal["INITIAL", "REPLAN"]


class Change(schemas.Request):
    vendor_id: uuid.UUID
    bay_id: uuid.UUID
    unload_start_at: AwareDatetime
    volunteer_ids: list[uuid.UUID] = Field(max_length=50)


class ManualIn(schemas.Request):
    expected_revision: int
    base_schedule_id: uuid.UUID
    changes: list[Change] = Field(min_length=1, max_length=500)


class PublishPlan(schemas.Request):
    expected_revision: int


class Ack(schemas.Request):
    schedule_id: uuid.UUID
