"""Replay protection for actions that must not happen twice. Callers hold the event row lock."""

import hashlib
import json
import uuid
from datetime import datetime

from fastapi import Header
from fastapi.encoders import jsonable_encoder
from sqlalchemy import UniqueConstraint, select
from sqlalchemy.orm import Mapped, Session

from app.core.errors import ApiError
from app.core.orm import Base, created, event_key, primary_key


class IdempotencyRecord(Base):
    __tablename__ = "idempotency_records"
    __table_args__ = (UniqueConstraint("actor_id", "event_id", "route", "key"),)

    id: Mapped[uuid.UUID] = primary_key()
    actor_id: Mapped[uuid.UUID]
    event_id: Mapped[uuid.UUID] = event_key()
    route: Mapped[str]
    key: Mapped[str]
    request_hash: Mapped[str]
    result: Mapped[dict]
    created_at: Mapped[datetime] = created()


def idempotency_key(
    key: str = Header(alias="Idempotency-Key", min_length=1, max_length=200),
) -> str:
    return key


def once(session: Session, principal, event_id, route: str, key: str, payload, action) -> dict:
    """Run action once per key within an event. Same key and payload returns the first result."""
    request_hash = hashlib.sha256(
        json.dumps(jsonable_encoder(payload), sort_keys=True).encode()
    ).hexdigest()
    record = session.scalar(
        select(IdempotencyRecord).where(
            IdempotencyRecord.actor_id == principal.actor_id,
            IdempotencyRecord.event_id == event_id,
            IdempotencyRecord.route == route,
            IdempotencyRecord.key == key,
        )
    )
    if record:
        if record.request_hash != request_hash:
            raise ApiError(409, "IDEMPOTENCY_CONFLICT", "This key was used for another request.")
        return record.result
    result = jsonable_encoder(action())
    session.add(
        IdempotencyRecord(
            actor_id=principal.actor_id,
            event_id=event_id,
            route=route,
            key=key,
            request_hash=request_hash,
            result=result,
        )
    )
    return result
