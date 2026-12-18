import uuid

from fastapi import APIRouter, Depends
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.core.errors import ApiError
from app.core.idempotency import idempotency_key, once
from app.core.orm import audit
from app.modules.allocation import service
from app.modules.allocation.models import StallAllocation
from app.modules.allocation.schemas import FinalizeIn, Preference, PreviewIn
from app.modules.auth.principal import DbSession, Principal, current_principal, require_organiser
from app.modules.events.access import owned_event, require_stage
from app.modules.participants.access import own_vendor
from app.modules.venue.models import Stall

router = APIRouter(prefix="/events/{event_id}", tags=["allocation"])


@router.post("/allocations/preview")
def preview(
    event_id: uuid.UUID,
    body: PreviewIn,
    principal: Principal = Depends(require_organiser),
    session: Session = DbSession,
):
    event = owned_event(session, principal, event_id, lock=True)
    return service.preview(session, event, body)


@router.post("/allocations/finalize")
def finalize(
    event_id: uuid.UUID,
    body: FinalizeIn,
    key: str = Depends(idempotency_key),
    principal: Principal = Depends(require_organiser),
    session: Session = DbSession,
):
    event = owned_event(session, principal, event_id, lock=True)

    def action():
        result = service.finalize(session, event, body)
        audit(session, principal, event.id, "allocation.finalized", body.candidate_id)
        return result

    return once(session, principal, event.id, "allocations.finalize", key, body, action)


def view(allocation: StallAllocation, code: str) -> dict:
    return {
        "id": allocation.id,
        "vendor_id": allocation.vendor_id,
        "stall_id": allocation.stall_id,
        "stall_code": code,
        "source": allocation.source,
        "status": allocation.status,
        "premium_paise": allocation.premium_paise,
        "created_at": allocation.created_at,
        "released_at": allocation.released_at,
    }


def rows(session: Session, *conditions):
    query = (
        select(StallAllocation, Stall.code)
        .join(
            Stall,
            (Stall.layout_version_id == StallAllocation.layout_version_id)
            & (Stall.id == StallAllocation.stall_id),
        )
        .where(*conditions)
        .order_by(StallAllocation.created_at, StallAllocation.status.desc())
    )
    return [view(allocation, code) for allocation, code in session.execute(query)]


@router.get("/allocations")
def list_allocations(
    event_id: uuid.UUID,
    principal: Principal = Depends(require_organiser),
    session: Session = DbSession,
):
    owned_event(session, principal, event_id)
    return {"items": rows(session, StallAllocation.event_id == event_id), "next_cursor": None}


@router.get("/vendors/{vendor_id}/allocation")
def vendor_allocation(
    event_id: uuid.UUID,
    vendor_id: uuid.UUID,
    principal: Principal = Depends(current_principal),
    session: Session = DbSession,
):
    event, vendor = own_vendor(session, principal, event_id, vendor_id)
    found = rows(
        session, StallAllocation.vendor_id == vendor.id, StallAllocation.status != "RELEASED"
    )
    allocation = None
    if found:
        premium = found[0]["premium_paise"]
        allocation = found[0] | {
            "base_fee_paise": event.base_fee_paise,
            "total_paise": event.base_fee_paise + premium,
        }
    return {"allocation": allocation}


@router.post("/vendors/{vendor_id}/allocation-preference")
def set_preference(
    event_id: uuid.UUID,
    vendor_id: uuid.UUID,
    body: Preference,
    principal: Principal = Depends(current_principal),
    session: Session = DbSession,
):
    event, vendor = own_vendor(session, principal, event_id, vendor_id, lock=True)
    require_stage(event, "DRAFT", "ONBOARDING")
    from app.modules.auction import service as auction

    current = auction.latest(session, event.id)
    if current is not None and current.status == "OPEN":
        if vendor.id in {row.vendor_id for row in auction.leaders(session, current.id).values()}:
            raise ApiError(409, "ALREADY_LEADING", "You cannot switch while you are leading.")
    vendor.allocation_preference = body.preference
    return {"vendor_id": vendor.id, "preference": vendor.allocation_preference}
