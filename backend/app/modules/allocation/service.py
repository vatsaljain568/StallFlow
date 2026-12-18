"""Preview, finalise and release stall allocations. Callers hold the event row lock."""

import secrets
import uuid
from datetime import timedelta

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.core.errors import ApiError
from app.core.orm import now
from app.modules.allocation.matching import match, problems
from app.modules.allocation.models import AllocationCandidate, StallAllocation
from app.modules.allocation.schemas import FinalizeIn, PreviewIn
from app.modules.events.access import require_revision, require_stage
from app.modules.events.models import Event
from app.modules.participants.models import Vendor
from app.modules.participants.schemas import REQUIREMENTS
from app.modules.venue import service as venue
from app.modules.venue.models import Stall, VenueLayout

CANDIDATE_TTL = timedelta(hours=1)


def needs(vendor: Vendor) -> dict:
    return {
        "width": vendor.required_width_m,
        "length": vendor.required_length_m,
        "electricity": vendor.requires_electricity,
        "water": vendor.requires_water,
        "category": vendor.category,
    }


def facts(stall: Stall) -> dict:
    return {
        "width": stall.width_m,
        "length": stall.length_m,
        "electricity": stall.electricity,
        "water": stall.water,
        "categories": stall.allowed_categories,
    }


def complete(vendor: Vendor) -> bool:
    return all(getattr(vendor, field) is not None for field in REQUIREMENTS)


def published(session: Session, event_id) -> tuple[VenueLayout, dict]:
    layout = venue.layout_row(session, event_id, "PUBLISHED")
    if layout is None:
        raise ApiError(409, "INVALID_TRANSITION", "Publish the venue first.")
    stalls = session.scalars(select(Stall).where(Stall.layout_version_id == layout.id))
    return layout, {stall.id: stall for stall in stalls}


def active_allocations(session: Session, event_id) -> list[StallAllocation]:
    return list(
        session.scalars(
            select(StallAllocation).where(
                StallAllocation.event_id == event_id, StallAllocation.status != "RELEASED"
            )
        )
    )


def confirmed_vendors(session: Session, event_id) -> dict:
    rows = session.scalars(
        select(Vendor).where(Vendor.event_id == event_id, Vendor.status == "CONFIRMED")
    )
    return {vendor.id: vendor for vendor in rows}


def pinned(body: PreviewIn, vendors: dict, stalls: dict) -> dict:
    taken: dict = {}
    for pin in body.pins:
        vendor, stall = vendors.get(pin.vendor_id), stalls.get(pin.stall_id)
        if vendor is None or vendor.id in taken:
            raise ApiError(422, "VALIDATION_ERROR", "Each pin needs a different confirmed vendor.")
        reserved = stall is not None and stall.stall_class == "RESERVED"
        used = any(other["stall_id"] == pin.stall_id for other in taken.values())
        if stall is None or used or reserved != (pin.source == "RESERVED"):
            raise ApiError(409, "STALL_UNAVAILABLE", "That stall cannot be pinned this way.")
        if not complete(vendor) or problems(needs(vendor), facts(stall)):
            raise ApiError(409, "INCOMPATIBLE_STALL", "The stall does not meet the vendor's needs.")
        taken[vendor.id] = {"stall_id": stall.id, "source": pin.source}
    return taken


def settle_auction(session: Session, event: Event) -> list:
    """Allocation waits for any open bidding. Returns the premium stalls already won."""
    from app.modules.auction import service as auction

    auction.expire_due(session, event)
    current = auction.latest(session, event.id)
    if current is not None and current.status == "OPEN":
        raise ApiError(409, "AUCTION_OPEN", "Close or cancel the auction before allocating.")
    return auction.held(session, event.id)


def preview(session: Session, event: Event, body: PreviewIn) -> dict:
    require_stage(event, "ONBOARDING")
    require_revision(event, body.expected_revision)
    won = settle_auction(session, event)
    _, stalls = published(session, event.id)
    everyone = confirmed_vendors(session, event.id)
    prize = {row.vendor_id: row.stall_id for row in won}
    vendors = {ident: v for ident, v in everyone.items() if ident not in prize}
    chosen = pinned(body, vendors, {i: s for i, s in stalls.items() if i not in prize.values()})
    chosen |= {v: {"stall_id": s, "source": "PREMIUM"} for v, s in prize.items() if v in everyone}
    vendors = everyone
    seed = body.seed if body.seed is not None else secrets.randbelow(2**31)
    used = {pin["stall_id"] for pin in chosen.values()}
    free = {
        ident: facts(stall)
        for ident, stall in stalls.items()
        if stall.stall_class != "RESERVED" and ident not in used
    }
    waiting = {
        ident: needs(vendor)
        for ident, vendor in vendors.items()
        if ident not in chosen and complete(vendor)
    }
    for vendor_id, stall_id in match(waiting, free, seed).items():
        chosen[vendor_id] = {"stall_id": stall_id, "source": "STANDARD"}

    unmatched = []
    for ident, vendor in sorted(vendors.items(), key=lambda item: str(item[0])):
        if ident in chosen:
            continue
        item = {"vendor_id": str(ident), "name": vendor.name, "details": []}
        if not complete(vendor):
            item["reason"] = "REQUIREMENTS_INCOMPLETE"
            item["details"] = [f for f in REQUIREMENTS if getattr(vendor, f) is None]
        elif any(not problems(needs(vendor), stall) for stall in free.values()):
            item["reason"] = "CAPACITY_SHORTAGE"
        else:
            item["reason"] = "NO_COMPATIBLE_STALL"
            item["details"] = sorted(
                {p for stall in free.values() for p in problems(needs(vendor), stall)}
            )
        unmatched.append(item)

    assignments = [
        {"vendor_id": str(v), "stall_id": str(a["stall_id"]), "source": a["source"]}
        for v, a in sorted(chosen.items(), key=lambda item: str(item[0]))
    ]
    candidate = AllocationCandidate(
        id=uuid.uuid4(),
        event_id=event.id,
        base_revision=event.planning_revision,
        seed=seed,
        result={"assignments": assignments, "unmatched": unmatched},
        expires_at=now() + CANDIDATE_TTL,
    )
    session.add(candidate)
    return {
        "candidate_id": candidate.id,
        "base_revision": candidate.base_revision,
        "seed": seed,
        "expires_at": candidate.expires_at,
        **candidate.result,
    }


def finalize(session: Session, event: Event, body: FinalizeIn) -> dict:
    require_stage(event, "ONBOARDING")
    require_revision(event, body.expected_revision)
    if any(row.status == "RESERVED" for row in settle_auction(session, event)):
        raise ApiError(
            409,
            "UNRESOLVED_PREMIUM_RESERVATION",
            "Confirm or release every premium reservation first.",
        )
    candidate = session.get(AllocationCandidate, body.candidate_id)
    if candidate is None or candidate.event_id != event.id:
        raise ApiError(404, "NOT_FOUND", "Preview not found.")
    if candidate.base_revision != event.planning_revision or candidate.expires_at <= now():
        raise ApiError(409, "STALE_REVISION", "That preview is out of date; preview again.")
    layout, _ = published(session, event.id)
    vendors = confirmed_vendors(session, event.id)
    excluded = {item.vendor_id: item.reason for item in body.excluded_vendors}
    if set(excluded) - set(vendors):
        raise ApiError(422, "VALIDATION_ERROR", "Only confirmed vendors can be excluded.")
    unresolved = [
        item["vendor_id"]
        for item in candidate.result["unmatched"]
        if uuid.UUID(item["vendor_id"]) not in excluded
    ]
    if unresolved:
        raise ApiError(
            422,
            "VALIDATION_ERROR",
            "Exclude every unmatched vendor with a reason, or fix their details.",
            {"unresolved_vendor_ids": unresolved},
        )
    allocations = []
    for item in candidate.result["assignments"]:
        vendor = vendors[uuid.UUID(item["vendor_id"])]
        if vendor.id in excluded:
            continue
        vendor.status, vendor.status_updated_at = "ALLOCATED", now()
        if item["source"] != "PREMIUM":  # a confirmed premium win already holds its stall
            session.add(
                StallAllocation(
                    event_id=event.id,
                    vendor_id=vendor.id,
                    layout_version_id=layout.id,
                    stall_id=uuid.UUID(item["stall_id"]),
                    source=item["source"],
                )
            )
        allocations.append(item)
    for vendor_id, reason in excluded.items():
        vendors[vendor_id].excluded_at = now()
        vendors[vendor_id].exclusion_reason = reason
        release(session, vendors[vendor_id])
    event.stage = "ALLOCATION_FINALIZED"
    event.planning_revision += 1
    return {
        "stage": event.stage,
        "planning_revision": event.planning_revision,
        "allocations": allocations,
        "excluded_vendor_ids": sorted(str(v) for v in excluded),
    }


def release(session: Session, vendor: Vendor) -> None:
    for allocation in active_allocations(session, vendor.event_id):
        if allocation.vendor_id == vendor.id:
            allocation.status, allocation.released_at = "RELEASED", now()


def reassign(session: Session, vendor: Vendor, stall_id) -> None:
    """Give a reinstated vendor their old stall if free, otherwise the stall named."""
    previous = session.scalar(
        select(StallAllocation)
        .where(StallAllocation.vendor_id == vendor.id)
        .order_by(StallAllocation.released_at.desc().nulls_last())
    )
    layout, stalls = published(session, vendor.event_id)
    wanted = stall_id or (previous.stall_id if previous else None)
    taken = {a.stall_id for a in active_allocations(session, vendor.event_id)}
    stall = stalls.get(wanted)
    if stall is None or wanted in taken:
        raise ApiError(409, "STALL_UNAVAILABLE", "Choose another free stall.")
    if not complete(vendor) or problems(needs(vendor), facts(stall)):
        raise ApiError(409, "INCOMPATIBLE_STALL", "The stall does not meet the vendor's needs.")
    session.add(
        StallAllocation(
            event_id=vendor.event_id,
            vendor_id=vendor.id,
            layout_version_id=layout.id,
            stall_id=wanted,
            source="RESERVED" if stall.stall_class == "RESERVED" else "STANDARD",
        )
    )
