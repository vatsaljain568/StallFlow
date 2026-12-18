"""Draft editing and publication. Callers hold the event row lock, which serialises writers."""

import uuid

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.core.errors import ApiError
from app.modules.events.access import require_stage
from app.modules.events.models import Event
from app.modules.venue.geometry import validate
from app.modules.venue.models import LoadingBay, Stall, VenueLayout, Zone
from app.modules.venue.schemas import LayoutDocument

EDITABLE_STAGES = ("DRAFT", "ONBOARDING")


def layout_row(session: Session, event_id, status: str) -> VenueLayout | None:
    return session.scalar(
        select(VenueLayout).where(VenueLayout.event_id == event_id, VenueLayout.status == status)
    )


def document(row: VenueLayout) -> dict:
    return {
        "width_m": row.width_m,
        "height_m": row.height_m,
        "grid_increment_m": row.grid_increment_m,
        "elements": row.geometry,
    }


def check_zones(session: Session, event_id, layout: LayoutDocument) -> None:
    known = set(session.scalars(select(Zone.id).where(Zone.event_id == event_id)))
    unknown = [
        {"field": f"elements.{index}.zone_id", "message": "Not a zone of this event."}
        for index, element in enumerate(layout.elements)
        if element.zone_id and element.zone_id not in known
    ]
    if unknown:
        raise ApiError(422, "VALIDATION_ERROR", "Unknown zone.", {"errors": unknown})


def require_draft_revision(current: int, expected: int) -> None:
    if current != expected:
        raise ApiError(
            409,
            "STALE_REVISION",
            "The layout changed; reload and try again.",
            {"current_draft_revision": current},
        )


def save_draft(
    session: Session, event: Event, layout: LayoutDocument, expected: int
) -> VenueLayout:
    require_stage(event, *EDITABLE_STAGES)
    check_zones(session, event.id, layout)
    draft = layout_row(session, event.id, "DRAFT")
    published = layout_row(session, event.id, "PUBLISHED")
    latest = draft or published
    require_draft_revision(latest.draft_revision if latest else 0, expected)
    if draft is None:
        draft = VenueLayout(
            id=uuid.uuid4(),
            event_id=event.id,
            version=published.version + 1 if published else 1,
            status="DRAFT",
        )
        session.add(draft)
    data = layout.model_dump(mode="json")
    draft.draft_revision = expected + 1
    draft.width_m, draft.height_m = layout.width_m, layout.height_m
    draft.grid_increment_m = layout.grid_increment_m
    draft.geometry = data["elements"]
    draft.validation_issues = validate(layout)
    return draft


def publish(session: Session, event: Event, expected_draft_revision: int) -> VenueLayout:
    require_stage(event, *EDITABLE_STAGES)
    from app.modules.auction import service as auction

    if auction.locked(session, event.id):
        raise ApiError(
            409, "AUCTION_LOCKED", "The venue is locked while bidding or reservations are open."
        )
    draft = layout_row(session, event.id, "DRAFT")
    published = layout_row(session, event.id, "PUBLISHED")
    latest = draft or published
    require_draft_revision(latest.draft_revision if latest else 0, expected_draft_revision)
    if draft is None:
        raise ApiError(409, "INVALID_TRANSITION", "There are no unpublished changes.")
    layout = LayoutDocument.model_validate(document(draft))
    check_zones(session, event.id, layout)
    issues = validate(layout)
    if issues:
        raise ApiError(422, "VALIDATION_ERROR", "Fix the layout first.", {"issues": issues})
    if published:
        published.status = "SUPERSEDED"
        session.flush()  # free the one-published-layout slot first
    draft.status = "PUBLISHED"
    for element in layout.elements:
        properties = element.properties
        common = {
            "layout_version_id": draft.id,
            "id": element.id,
            "event_id": event.id,
            "code": element.code,
            "zone_id": element.zone_id,
        }
        if element.kind == "STALL":
            session.add(
                Stall(
                    **common,
                    width_m=element.width_m,
                    length_m=element.height_m,
                    **properties,
                )
            )
        elif element.kind == "LOADING_BAY":
            session.add(
                LoadingBay(
                    **common,
                    allowed_vehicle_types=properties["allowed_vehicle_types"],
                    availability_start_at=properties["availability_start_at"],
                    availability_end_at=properties["availability_end_at"],
                    active=properties["active"],
                )
            )
    event.planning_revision += 1
    return draft
