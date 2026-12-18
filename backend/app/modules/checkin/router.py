import uuid

from fastapi import APIRouter, Depends
from pydantic import Field
from sqlalchemy.orm import Session

from app.core import schemas
from app.modules.auth.principal import DbSession, Principal, current_principal, require_organiser
from app.modules.checkin import service
from app.modules.events.access import owned_event
from app.modules.participants.access import own_vendor
from app.modules.participants.router import vendor_view

router = APIRouter(prefix="/events/{event_id}", tags=["check-in"])


class ScanIn(schemas.Request):
    code: str = Field(min_length=1, max_length=200)


@router.post("/vendors/{vendor_id}/check-in-code")
def issue_code(
    event_id: uuid.UUID,
    vendor_id: uuid.UUID,
    principal: Principal = Depends(current_principal),
    session: Session = DbSession,
):
    event, vendor = own_vendor(session, principal, event_id, vendor_id, lock=True)
    return service.issue(session, event, vendor, principal)


@router.post("/check-in/scan")
def scan_code(
    event_id: uuid.UUID,
    body: ScanIn,
    principal: Principal = Depends(require_organiser),
    session: Session = DbSession,
):
    event = owned_event(session, principal, event_id, lock=True)
    vendor = service.scan(session, event, principal, body.code)
    return {"vendor": vendor_view(vendor), "checked_in_at": vendor.checked_in_at}
