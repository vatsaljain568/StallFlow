from typing import Literal

from pydantic import Field

from app.core import schemas


class BenchmarkIn(schemas.Request):
    seed: int = Field(default=1, ge=0, le=2**31 - 1)
    scenario: Literal["DEFAULT"] = "DEFAULT"
