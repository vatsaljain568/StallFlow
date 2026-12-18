"""QR check-in. A vendor asks for a one-time code; staff scan it to record the arrival.

Callers hold the event row lock. The code is a random secret shown once and stored only as a
hash, so a database leak cannot be used to check anyone in.
"""

import io
import uuid
from datetime import timedelta

import segno
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.core.errors import ApiError
from app.core.orm import audit, now
from app.modules.auth.tokens import digest, new_secret
from app.modules.checkin.models import CheckInCode
from app.modules.events.models import Event
from app.modules.operations import service as operations
from app.modules.participants.models import Vendor

PREFIX = "SFCI."
CODE_TTL = timedelta(hours=12)
CHECK_IN_STAGES = ("ALLOCATION_FINALIZED", "SETUP_ACTIVE")


def qr_svg(payload: str) -> str:
    buffer = io.BytesIO()
    segno.make(payload, error="m").save(
        buffer, kind="svg", scale=6, border=2, xmldecl=False, nl=False
    )
    return buffer.getvalue().decode()


def issue(session: Session, event: Event, vendor: Vendor, principal) -> dict:
    operations.require_stage(event, *CHECK_IN_STAGES)
    if vendor.checked_in_at is not None:
        raise ApiError(409, "ALREADY_CHECKED_IN", "This vendor has already checked in.")
    if vendor.status not in ("ALLOCATED", "SCHEDULED"):
        raise operations.refuse(vendor, "check in")
    moment = now()
    for old in session.scalars(
        select(CheckInCode).where(
            CheckInCode.vendor_id == vendor.id,
            CheckInCode.used_at.is_(None),
            CheckInCode.revoked_at.is_(None),
        )
    ):
        old.revoked_at = moment
    secret = new_secret()
    row = CheckInCode(
        id=uuid.uuid4(),
        event_id=event.id,
        vendor_id=vendor.id,
        token_hash=digest(secret),
        expires_at=moment + CODE_TTL,
    )
    session.add(row)
    session.flush()
    audit(session, principal, event.id, "vendor.check_in_code_issued", vendor.id)
    code = PREFIX + secret
    return {
        "vendor_id": vendor.id,
        "code": code,
        "expires_at": row.expires_at,
        "qr_svg": qr_svg(code),
    }


def invalid() -> ApiError:
    return ApiError(404, "INVALID_CODE", "This code is not valid for this event.")


def scan(session: Session, event: Event, principal, code: str) -> Vendor:
    if not code.startswith(PREFIX):
        raise invalid()
    row = session.scalar(
        select(CheckInCode)
        .where(CheckInCode.token_hash == digest(code.removeprefix(PREFIX)))
        .with_for_update()
    )
    if row is None or row.event_id != event.id:
        raise invalid()
    if row.used_at is not None:
        raise ApiError(409, "CODE_USED", "This code has already been used.")
    if row.revoked_at is not None:
        raise ApiError(409, "CODE_REPLACED", "A newer code was issued; ask for the latest one.")
    if row.expires_at <= now():
        raise ApiError(409, "CODE_EXPIRED", "This code has expired; ask for a new one.")
    vendor = session.get(Vendor, row.vendor_id)
    operations.check_in(session, event, vendor, principal, None)
    row.used_at = now()
    return vendor
