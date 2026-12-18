"""Worker step: close auctions whose time is up and release reservations nobody answered.

Bids are judged by the server clock, so a slow worker never lets a late bid through.
"""

import logging

from sqlalchemy import select

from app.core.config import Settings
from app.core.orm import now
from app.modules.allocation.models import StallAllocation
from app.modules.auction import service
from app.modules.auction.models import Auction, Bid
from app.modules.events.models import Event

log = logging.getLogger("stallflow.worker")


def run_once(sessions, settings: Settings) -> bool:
    """Handle one due auction. Returns True when something was done."""
    with sessions.begin() as session:
        waiting = (
            select(StallAllocation.id)
            .join(Bid, Bid.id == StallAllocation.bid_id)
            .where(
                Bid.auction_id == Auction.id,
                StallAllocation.source == "PREMIUM",
                StallAllocation.status == "RESERVED",
            )
            .exists()
        )
        moment = now()
        due = session.scalar(
            select(Auction)
            .where(
                ((Auction.status == "OPEN") & (Auction.close_at <= moment))
                | (
                    (Auction.status == "CLOSED")
                    & (Auction.confirmation_deadline <= moment)
                    & waiting
                )
            )
            .order_by(Auction.close_at)
            .limit(1)
        )
        if due is None:
            return False
        event = session.scalar(select(Event).where(Event.id == due.event_id).with_for_update())
        session.refresh(due)
        if due.status == "OPEN":
            service.close_round(session, event, service.system(event))
            log.info("auction closed")
        else:
            log.info("released %s unanswered reservation(s)", service.expire_due(session, event))
        return True
