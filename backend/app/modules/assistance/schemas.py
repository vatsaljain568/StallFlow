import uuid
from typing import Literal

from pydantic import Field

from app.core import schemas

Category = Literal["ELECTRICITY", "WATER", "EQUIPMENT", "SUPPLIES", "EXTRA_HELP", "GENERAL"]
Priority = Literal["LOW", "NORMAL", "HIGH"]


class RequestIn(schemas.Request):
    vendor_id: uuid.UUID | None = None
    category: Category
    description: str = Field(min_length=1, max_length=2000)
    priority: Priority = "NORMAL"
    helpers_requested: int = Field(ge=1, le=50)


class RequestPatch(schemas.Request):
    priority: Priority | None = None
    helpers_requested: int | None = Field(default=None, ge=1, le=50)
    reason: str = Field(min_length=1, max_length=500)


class NoteIn(schemas.Request):
    note: str = Field(min_length=1, max_length=2000)


class AssignIn(schemas.Request):
    volunteer_ids: list[uuid.UUID] = Field(min_length=1, max_length=50)
    reason: str | None = Field(default=None, max_length=500)


class StartIn(schemas.Request):
    notes: str | None = Field(default=None, max_length=1000)


class FeedbackIn(schemas.Request):
    description: str = Field(min_length=1, max_length=2000)


class ResolveIn(schemas.Request):
    resolution_note: str = Field(min_length=1, max_length=2000)


class UnableIn(schemas.Request):
    reason: str = Field(min_length=1, max_length=500)


class RequeueIn(schemas.Request):
    reason: str = Field(min_length=1, max_length=500)
    confirmed_released: bool = False


class CancelIn(schemas.Request):
    reason: str = Field(min_length=1, max_length=500)
    confirmed_released: bool = False
