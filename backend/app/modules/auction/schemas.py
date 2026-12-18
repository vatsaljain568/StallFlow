import uuid

from pydantic import AwareDatetime, Field, model_validator

from app.core import schemas


class AuctionIn(schemas.Request):
    open_at: AwareDatetime
    close_at: AwareDatetime
    confirmation_deadline: AwareDatetime
    min_increment_paise: int = Field(gt=0, le=10**12)

    @model_validator(mode="after")
    def in_order(self):
        if not self.open_at < self.close_at < self.confirmation_deadline:
            raise ValueError("Times must run open_at, then close_at, then confirmation_deadline.")
        return self


class OpenIn(schemas.Request):
    expected_revision: int


class BidIn(schemas.Request):
    stall_id: uuid.UUID
    amount_paise: int = Field(gt=0, le=10**12)


class CancelIn(schemas.Request):
    reason: str = Field(min_length=1, max_length=500)


class ConfirmIn(schemas.Request):
    accepted: bool
