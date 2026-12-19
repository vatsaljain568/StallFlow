"""Premium stall bidding. Callers hold the event row lock, so bids on one event are serial.

Money is simulated integer paise. A bid never moves money; a winner only gets a reservation
that they (or the organiser) confirm or release before the confirmation deadline.
"""

import uuid
from types import SimpleNamespace

from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app.core.errors import ApiError
from app.core.orm import audit, now
from app.modules.allocation import service as allocation
from app.modules.allocation.matching import match, problems
from app.modules.allocation.models import StallAllocation
from app.modules.auction.models import Auction, Bid, BidLeader
from app.modules.auction.schemas import AuctionIn
from app.modules.events.access import require_revision, require_stage
from app.modules.events.models import Event
from app.modules.notifications.models import Notification
from app.modules.participants.models import Vendor


def latest(session: Session, event_id) -> Auction | None:
    """The newest round, cancelled or not. Older cancelled rounds stay as history."""
    return session.scalar(
        select(Auction)
        .where(Auction.event_id == event_id)
        .order_by(Auction.created_at.desc(), Auction.id)
        .limit(1)
    )


def required(session: Session, event_id) -> Auction:
    auction = latest(session, event_id)
    if auction is None:
        raise ApiError(409, "NO_AUCTION", "There is no auction for this event.")
    return auction


def rupees(paise: int) -> str:
    whole, rest = divmod(paise, 100)
    return f"₹{whole:,}.{rest:02d}" if rest else f"₹{whole:,}"


def result_message(outcome: str, code: str | None, amount: int | None) -> str:
    if outcome == "WON":
        return f"You won stall {code} with {rupees(amount)}. Confirm it to keep it."
    if outcome == "EXPIRED":
        return "Your premium stall was released because it was not confirmed in time."
    if outcome == "CANCELLED":
        return "The auction was cancelled."
    return "Bidding has closed. You did not win a premium stall."


def tell(
    session: Session,
    event: Event,
    vendor_id,
    outcome: str,
    stall_id=None,
    amount=None,
    code=None,
):
    payload = {"outcome": outcome, "message": result_message(outcome, code, amount)}
    if stall_id is not None:
        payload["stall_id"] = str(stall_id)
    if amount is not None:
        payload["amount_paise"] = amount
    session.add(
        Notification(
            event_id=event.id,
            subject_type="VENDOR",
            subject_id=vendor_id,
            kind="AUCTION_RESULT",
            payload=payload,
        )
    )


def premium_stalls(session: Session, event_id) -> dict:
    _, stalls = allocation.published(session, event_id)
    return {ident: stall for ident, stall in stalls.items() if stall.stall_class == "PREMIUM"}


def configure(session: Session, event: Event, body: AuctionIn) -> Auction:
    require_stage(event, "DRAFT", "ONBOARDING")
    auction = latest(session, event.id)
    if auction is not None and auction.status in ("OPEN", "CLOSED"):
        raise ApiError(
            409,
            "AUCTION_LOCKED",
            "The rules cannot change now. Cancel this round to start a new one.",
        )
    if auction is None or auction.status == "CANCELLED":
        auction = Auction(id=uuid.uuid4(), event_id=event.id)
        session.add(auction)
    auction.status = "DRAFT"
    auction.open_at = body.open_at
    auction.close_at = body.close_at
    auction.confirmation_deadline = body.confirmation_deadline
    auction.min_increment_paise = body.min_increment_paise
    session.flush()
    return auction


def warnings(session: Session, event: Event) -> list[str]:
    """Bidding stays optional only if standard stalls could seat every confirmed vendor."""
    _, stalls = allocation.published(session, event.id)
    standard = {
        ident: allocation.facts(stall)
        for ident, stall in stalls.items()
        if stall.stall_class == "STANDARD"
    }
    vendors = allocation.confirmed_vendors(session, event.id)
    waiting = {i: allocation.needs(v) for i, v in vendors.items() if allocation.complete(v)}
    seated = match(waiting, standard, 0)
    return ["STANDARD_CAPACITY_SHORT"] if len(seated) < len(vendors) else []


def open_round(session: Session, event: Event, expected_revision: int) -> tuple[Auction, list]:
    require_stage(event, "ONBOARDING")
    require_revision(event, expected_revision)
    auction = required(session, event.id)
    if auction.status != "DRAFT":
        raise ApiError(409, "INVALID_TRANSITION", f"The auction is already {auction.status}.")
    if not premium_stalls(session, event.id):
        raise ApiError(409, "NO_PREMIUM_STALLS", "Publish a venue with at least one premium stall.")
    if auction.close_at <= now():
        raise ApiError(422, "VALIDATION_ERROR", "The closing time has already passed.")
    auction.status = "OPEN"
    return auction, warnings(session, event)


def accepting(auction: Auction | None) -> bool:
    moment = now()
    return (
        auction is not None
        and auction.status == "OPEN"
        and auction.open_at <= moment < auction.close_at
    )


def leaders(session: Session, auction_id) -> dict:
    rows = session.scalars(select(BidLeader).where(BidLeader.auction_id == auction_id))
    return {row.stall_id: row for row in rows}


def summary(
    auction: Auction, stall, leader: BidLeader | None, vendor_id=None, bid_stalls=()
) -> dict:
    highest = leader.amount_paise if leader else None
    floor = stall.min_bid_paise or 0
    if leader is None:
        status = None
    elif vendor_id is not None and leader.vendor_id == vendor_id:
        status = "LEADING"
    else:
        status = None
    if status is None and vendor_id is not None and stall.id in bid_stalls:
        status = "OUTBID"
    return {
        "stall_id": stall.id,
        "code": stall.code,
        "highest_bid_paise": highest,
        "minimum_next_bid_paise": (
            highest + auction.min_increment_paise if highest is not None else floor
        ),
        "my_status": status,
        "closes_at": auction.close_at,
    }


def place_bid(session: Session, event: Event, vendor: Vendor, body) -> dict:
    require_stage(event, "ONBOARDING")
    auction = latest(session, event.id)
    if not accepting(auction):
        raise ApiError(409, "AUCTION_CLOSED", "Bidding is not open right now.")
    stall = premium_stalls(session, event.id).get(body.stall_id)
    if stall is None:
        raise ApiError(409, "STALL_UNAVAILABLE", "That stall is not up for bidding.")
    if vendor.status != "CONFIRMED" or vendor.allocation_preference != "PREMIUM":
        raise ApiError(
            409, "NOT_ELIGIBLE", "Confirm your place and choose premium to take part in bidding."
        )
    if not allocation.complete(vendor) or problems(
        allocation.needs(vendor), allocation.facts(stall)
    ):
        raise ApiError(409, "INCOMPATIBLE_STALL", "The stall does not meet your needs.")
    current = leaders(session, auction.id)
    mine = next((row for row in current.values() if row.vendor_id == vendor.id), None)
    if mine is not None and mine.stall_id != stall.id:
        raise ApiError(409, "ALREADY_LEADING", "You are already leading on another stall.")
    leader = current.get(stall.id)
    minimum = (
        leader.amount_paise + auction.min_increment_paise if leader else stall.min_bid_paise or 0
    )
    if body.amount_paise < minimum:
        raise ApiError(
            409, "BID_TOO_LOW", "Your bid is too low.", {"minimum_next_bid_paise": minimum}
        )
    bid = Bid(
        id=uuid.uuid4(),
        event_id=event.id,
        auction_id=auction.id,
        stall_id=stall.id,
        vendor_id=vendor.id,
        amount_paise=body.amount_paise,
    )
    session.add(bid)
    session.flush()
    if leader is not None and leader.vendor_id != vendor.id:
        tell_outbid(session, event, leader, stall, body.amount_paise)
    if leader is None:
        leader = BidLeader(auction_id=auction.id, stall_id=stall.id, vendor_id=vendor.id)
        session.add(leader)
    leader.vendor_id, leader.bid_id, leader.amount_paise = vendor.id, bid.id, bid.amount_paise
    session.flush()
    bid_stalls = {stall.id}
    return {
        "bid_id": bid.id,
        "amount_paise": bid.amount_paise,
        "summary": summary(auction, stall, leader, vendor.id, bid_stalls),
    }


def tell_outbid(session: Session, event: Event, leader: BidLeader, stall, highest: int) -> None:
    session.add(
        Notification(
            event_id=event.id,
            subject_type="VENDOR",
            subject_id=leader.vendor_id,
            kind="AUCTION_OUTBID",
            payload={
                "stall_id": str(stall.id),
                "code": stall.code,
                "message": (
                    f"You were outbid on stall {stall.code}. "
                    f"The highest bid is now {rupees(highest)}."
                ),
            },
        )
    )


def reservations(session: Session, auction: Auction) -> list[StallAllocation]:
    bids = select(Bid.id).where(Bid.auction_id == auction.id)
    return list(
        session.scalars(
            select(StallAllocation)
            .where(StallAllocation.source == "PREMIUM", StallAllocation.bid_id.in_(bids))
            .order_by(StallAllocation.stall_id)
        )
    )


def closed_result(session: Session, auction: Auction) -> dict:
    return {
        "status": auction.status,
        "closed_at": auction.closed_at,
        "reservations": len(reservations(session, auction)),
    }


def system(event: Event):
    return SimpleNamespace(actor_type="SYSTEM", actor_id=event.id)


def close_round(session: Session, event: Event, principal, due_only: bool = False) -> dict:
    auction = required(session, event.id)
    if auction.status == "CLOSED":
        return closed_result(session, auction)
    if auction.status != "OPEN":
        raise ApiError(409, "INVALID_TRANSITION", f"The auction is {auction.status}.")
    if now() < auction.close_at:
        raise ApiError(409, "AUCTION_STILL_OPEN", "The closing time has not been reached.")
    layout, stalls = allocation.published(session, event.id)
    vendors = {v.id: v for v in session.scalars(select(Vendor).where(Vendor.event_id == event.id))}
    bidders = {
        row.vendor_id for row in session.scalars(select(Bid).where(Bid.auction_id == auction.id))
    }
    won = set()
    for stall_id, leader in sorted(leaders(session, auction.id).items(), key=lambda i: str(i[0])):
        vendor = vendors.get(leader.vendor_id)
        if vendor is None or vendor.status != "CONFIRMED":
            continue  # no longer eligible; the stall goes back to the standard pool
        session.add(
            StallAllocation(
                event_id=event.id,
                vendor_id=vendor.id,
                layout_version_id=layout.id,
                stall_id=stall_id,
                source="PREMIUM",
                status="RESERVED",
                premium_paise=leader.amount_paise,
                bid_id=leader.bid_id,
            )
        )
        won.add(vendor.id)
        tell(session, event, vendor.id, "WON", stall_id, leader.amount_paise, stalls[stall_id].code)
    for vendor_id in sorted(bidders - won, key=str):
        tell(session, event, vendor_id, "LOST")
    auction.status, auction.closed_at = "CLOSED", now()
    event.planning_revision += 1
    session.flush()
    audit(session, principal, event.id, "auction.closed", auction.id, winners=len(won))
    return closed_result(session, auction)


def cancel_round(session: Session, event: Event, principal, reason: str) -> dict:
    auction = required(session, event.id)
    if auction.status == "CANCELLED":
        return {"status": "CANCELLED", "released": 0}
    require_stage(event, "ONBOARDING")
    released = 0
    for row in reservations(session, auction):
        if row.status == "RESERVED":
            row.status, row.released_at = "RELEASED", now()
            released += 1
    bidders = session.scalars(select(Bid.vendor_id).where(Bid.auction_id == auction.id).distinct())
    for vendor_id in sorted(set(bidders), key=str):
        tell(session, event, vendor_id, "CANCELLED")
    auction.status, auction.cancel_reason = "CANCELLED", reason
    event.planning_revision += 1
    audit(session, principal, event.id, "auction.cancelled", auction.id, released=released)
    return {"status": "CANCELLED", "released": released}


def expire_due(session: Session, event: Event) -> int:
    """Release reservations nobody answered before the deadline. Safe to call repeatedly."""
    auction = latest(session, event.id)
    if auction is None or auction.status != "CLOSED" or now() < auction.confirmation_deadline:
        return 0
    expired = [row for row in reservations(session, auction) if row.status == "RESERVED"]
    for row in expired:
        row.status, row.released_at = "RELEASED", now()
        tell(session, event, row.vendor_id, "EXPIRED", row.stall_id)
    if expired:
        event.planning_revision += 1
    return len(expired)


def held(session: Session, event_id) -> list[StallAllocation]:
    return [
        row for row in allocation.active_allocations(session, event_id) if row.source == "PREMIUM"
    ]


def unresolved(session: Session, event_id) -> list[StallAllocation]:
    return [row for row in held(session, event_id) if row.status == "RESERVED"]


def locked(session: Session, event_id) -> bool:
    """True while bidding is open or a premium reservation is still waiting for an answer."""
    auction = latest(session, event_id)
    return (auction is not None and auction.status == "OPEN") or bool(unresolved(session, event_id))


def protect_premium(session: Session, event: Event, vendor: Vendor) -> None:
    """Refuse a vendor edit that would leave their lead or premium stall unusable."""
    auction = latest(session, event.id)
    if auction is None or auction.status not in ("OPEN", "CLOSED"):
        return
    stall_ids = {row.stall_id for row in held(session, event.id) if row.vendor_id == vendor.id}
    stall_ids |= {
        row.stall_id
        for row in leaders(session, auction.id).values()
        if row.vendor_id == vendor.id and auction.status == "OPEN"
    }
    if not stall_ids:
        return
    _, stalls = allocation.published(session, event.id)
    for stall_id in stall_ids:
        if not allocation.complete(vendor) or problems(
            allocation.needs(vendor), allocation.facts(stalls[stall_id])
        ):
            raise ApiError(
                409,
                "LEAD_INVALIDATED",
                "This would break the vendor's bid or premium stall. Cancel the round first.",
            )


def respond(session: Session, event: Event, row: StallAllocation, accepted: bool, principal):
    """Returns (allocation, expired). Expiry is saved, so the caller reports it without raising."""
    if row.status == "CONFIRMED":
        if accepted:
            return row, False
        raise ApiError(409, "ALREADY_CONFIRMED", "A confirmed stall cannot be handed back here.")
    if row.status == "RELEASED":
        raise ApiError(409, "ALLOCATION_RELEASED", "This reservation is no longer held.")
    auction = required(session, event.id)
    if now() >= auction.confirmation_deadline:
        expire_due(session, event)
        return row, True
    if accepted:
        row.status = "CONFIRMED"
        action = "auction.reservation_confirmed"
    else:
        row.status, row.released_at = "RELEASED", now()
        event.planning_revision += 1
        action = "auction.reservation_declined"
    audit(session, principal, event.id, action, row.id)
    return row, False


def view(session: Session, event: Event, principal) -> dict:
    auction = latest(session, event.id)
    if auction is None:
        return {"status": "DISABLED"}
    vendor_id = principal.actor_id if principal.actor_type == "VENDOR" else None
    try:
        stalls = premium_stalls(session, event.id)
    except ApiError:
        stalls = {}  # the venue is not published yet
    current = leaders(session, auction.id)
    bid_stalls = set()
    if vendor_id is not None:
        bid_stalls = set(
            session.scalars(
                select(Bid.stall_id).where(Bid.auction_id == auction.id, Bid.vendor_id == vendor_id)
            )
        )
    items = []
    for stall in sorted(stalls.values(), key=lambda s: s.code):
        row = summary(auction, stall, current.get(stall.id), vendor_id, bid_stalls)
        row["min_bid_paise"] = stall.min_bid_paise
        items.append(row)
    result = {
        "status": auction.status,
        "open_at": auction.open_at,
        "close_at": auction.close_at,
        "confirmation_deadline": auction.confirmation_deadline,
        "min_increment_paise": auction.min_increment_paise,
        "stalls": items,
    }
    if vendor_id is None:
        result["bid_count"] = bid_total(session, auction)
        result["revenue"] = revenue(session, event.id, current)
        bidding_ahead = event.stage == "ONBOARDING" and auction.status in ("DRAFT", "OPEN")
        result["warnings"] = warnings(session, event) if bidding_ahead and stalls else []
    else:
        result["my_reservation"] = mine(session, auction, vendor_id)
    return result


def bid_total(session: Session, auction: Auction) -> int:
    return session.scalar(select(func.count()).select_from(Bid).where(Bid.auction_id == auction.id))


def revenue(session: Session, event_id, current: dict) -> dict:
    sums = {"RESERVED": 0, "CONFIRMED": 0}
    for row in held(session, event_id):
        sums[row.status] += row.premium_paise
    return {
        "potential_paise": sum(row.amount_paise for row in current.values()),
        "reserved_paise": sums["RESERVED"],
        "confirmed_paise": sums["CONFIRMED"],
    }


def mine(session: Session, auction: Auction, vendor_id) -> dict | None:
    for row in reservations(session, auction):
        if row.vendor_id == vendor_id and row.status != "RELEASED":
            return {
                "allocation_id": row.id,
                "stall_id": row.stall_id,
                "status": row.status,
                "premium_paise": row.premium_paise,
                "confirm_by": auction.confirmation_deadline,
            }
    return None


def premium_report(session: Session, event: Event) -> dict | None:
    auction = latest(session, event.id)
    if auction is None:
        return None
    current = leaders(session, auction.id)
    return {
        "status": auction.status,
        "bid_count": bid_total(session, auction),
        **revenue(session, event.id, current),
    }
