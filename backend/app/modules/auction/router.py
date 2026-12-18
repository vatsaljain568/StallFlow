import uuid

from fastapi import APIRouter, Depends, Request
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.core.errors import ApiError, error_response
from app.core.idempotency import idempotency_key, once
from app.core.orm import audit
from app.modules.allocation.models import StallAllocation
from app.modules.auction import service
from app.modules.auction.schemas import AuctionIn, BidIn, CancelIn, ConfirmIn, OpenIn
from app.modules.auth.principal import DbSession, Principal, current_principal, require_organiser
from app.modules.events.access import member_event, not_found, owned_event
from app.modules.participants.access import own_vendor

router = APIRouter(prefix="/events/{event_id}", tags=["auction"])


@router.put("/auction")
def configure(
    event_id: uuid.UUID,
    body: AuctionIn,
    principal: Principal = Depends(require_organiser),
    session: Session = DbSession,
):
    event = owned_event(session, principal, event_id, lock=True)
    auction = service.configure(session, event, body)
    audit(session, principal, event.id, "auction.configured", auction.id)
    return {
        "status": auction.status,
        "open_at": auction.open_at,
        "close_at": auction.close_at,
        "confirmation_deadline": auction.confirmation_deadline,
        "min_increment_paise": auction.min_increment_paise,
    }


@router.post("/auction/open")
def open_auction(
    event_id: uuid.UUID,
    body: OpenIn,
    principal: Principal = Depends(require_organiser),
    session: Session = DbSession,
):
    event = owned_event(session, principal, event_id, lock=True)
    service.required(session, event.id)
    auction, warnings = service.open_round(session, event, body.expected_revision)
    audit(session, principal, event.id, "auction.opened", auction.id)
    return {"status": auction.status, "close_at": auction.close_at, "warnings": warnings}


@router.get("/auction")
def read_auction(
    event_id: uuid.UUID,
    principal: Principal = Depends(current_principal),
    session: Session = DbSession,
):
    event = member_event(session, principal, event_id)
    if principal.actor_type not in ("ORGANISER", "VENDOR"):
        raise ApiError(403, "FORBIDDEN", "Not available to your role.")
    return service.view(session, event, principal)


@router.post("/auction/bids")
def bid(
    event_id: uuid.UUID,
    body: BidIn,
    key: str = Depends(idempotency_key),
    principal: Principal = Depends(current_principal),
    session: Session = DbSession,
):
    if principal.actor_type != "VENDOR":
        member_event(session, principal, event_id)
        raise ApiError(403, "FORBIDDEN", "Only vendors can bid.")
    event, vendor = own_vendor(session, principal, event_id, principal.actor_id, lock=True)

    def action():
        result = service.place_bid(session, event, vendor, body)
        audit(
            session,
            principal,
            event.id,
            "auction.bid",
            result["bid_id"],
            stall_id=str(body.stall_id),
        )
        return result

    return once(session, principal, event.id, "auction.bid", key, body, action)


@router.post("/auction/close")
def close(
    event_id: uuid.UUID,
    principal: Principal = Depends(require_organiser),
    session: Session = DbSession,
):
    event = owned_event(session, principal, event_id, lock=True)
    service.required(session, event.id)
    return service.close_round(session, event, principal)


@router.post("/auction/cancel")
def cancel(
    event_id: uuid.UUID,
    body: CancelIn,
    principal: Principal = Depends(require_organiser),
    session: Session = DbSession,
):
    event = owned_event(session, principal, event_id, lock=True)
    service.required(session, event.id)
    return service.cancel_round(session, event, principal, body.reason)


@router.post("/allocations/{allocation_id}/confirm")
def confirm(
    event_id: uuid.UUID,
    allocation_id: uuid.UUID,
    body: ConfirmIn,
    request: Request,
    principal: Principal = Depends(current_principal),
    session: Session = DbSession,
):
    if principal.actor_type not in ("ORGANISER", "VENDOR"):
        member_event(session, principal, event_id)
        raise ApiError(403, "FORBIDDEN", "Not available to your role.")
    event = member_event(session, principal, event_id, lock=True)
    row = session.scalar(
        select(StallAllocation).where(
            StallAllocation.id == allocation_id,
            StallAllocation.event_id == event.id,
            StallAllocation.source == "PREMIUM",
        )
    )
    if row is None or (principal.actor_type == "VENDOR" and row.vendor_id != principal.actor_id):
        raise not_found()
    row, expired = service.respond(session, event, row, body.accepted, principal)
    if expired:  # answered with an error, but without rolling back the release
        return error_response(
            request, 409, "CONFIRMATION_EXPIRED", "The confirmation deadline has passed."
        )
    return {"id": row.id, "status": row.status, "premium_paise": row.premium_paise}
