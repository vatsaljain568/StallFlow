from pydantic import BaseModel, ConfigDict


class Request(BaseModel):
    """Request bodies reject unknown fields, so callers cannot set owner or stage."""

    model_config = ConfigDict(extra="forbid", str_strip_whitespace=True)


class Response(BaseModel):
    model_config = ConfigDict(from_attributes=True)
