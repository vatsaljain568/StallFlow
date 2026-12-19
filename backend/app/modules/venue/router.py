import uuid

from fastapi import APIRouter, Depends
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.core.errors import ApiError
from app.core.orm import audit, now
from app.modules.auth.principal import DbSession, Principal, current_principal, require_organiser
from app.modules.events.access import member_event, not_found, owned_event, require_revision
from app.modules.events.models import Event
from app.modules.participants.models import Unavailability, Volunteer
from app.modules.scheduling.service import changed
from app.modules.venue import service, views
from app.modules.venue.geometry import validate
from app.modules.venue.models import LoadingBay, Zone
from app.modules.venue.schemas import (
    BayHours,
    DraftSave,
    LayoutDocument,
    PublishIn,
    ZoneCreate,
    ZonePatch,
)

router = APIRouter(prefix="/events/{event_id}", tags=["venue"])


@router.get("/venue/draft")
def read_draft(
    event_id: uuid.UUID,
    principal: Principal = Depends(require_organiser),
    session: Session = DbSession,
):
    event = owned_event(session, principal, event_id)
    row = service.layout_row(session, event_id, "DRAFT") or service.layout_row(
        session, event_id, "PUBLISHED"
    )
    return {
        "layout_version": row.version if row else None,
        "draft_revision": row.draft_revision if row else 0,
        "planning_revision": event.planning_revision,
        "issues": row.validation_issues if row else [],
        "layout": service.document(row) if row else None,
    }


@router.put("/venue/draft")
def save_draft(
    event_id: uuid.UUID,
    body: DraftSave,
    principal: Principal = Depends(require_organiser),
    session: Session = DbSession,
):
    event = owned_event(session, principal, event_id, lock=True)
    draft = service.save_draft(session, event, body, body.expected_draft_revision)
    return {
        "draft_revision": draft.draft_revision,
        "valid": not draft.validation_issues,
        "issues": draft.validation_issues,
        "layout": service.document(draft),  # carries server-generated element ids
    }


@router.post("/venue/validate")
def validate_layout(
    event_id: uuid.UUID,
    body: LayoutDocument,
    principal: Principal = Depends(require_organiser),
    session: Session = DbSession,
):
    owned_event(session, principal, event_id)
    service.check_zones(session, event_id, body)
    issues = validate(body)
    return {"valid": not issues, "issues": issues}


@router.post("/venue/publish")
def publish_venue(
    event_id: uuid.UUID,
    body: PublishIn,
    principal: Principal = Depends(require_organiser),
    session: Session = DbSession,
):
    event = owned_event(session, principal, event_id, lock=True)
    require_revision(event, body.expected_revision)
    layout = service.publish(session, event, body.expected_draft_revision)
    audit(session, principal, event.id, "venue.published", layout.id, version=layout.version)
    return {
        "layout_version": layout.version,
        "draft_revision": layout.draft_revision,
        "planning_revision": event.planning_revision,
    }


def bay_window(event: Event, bay: LoadingBay):
    """A blank bay time follows the event's setup start and load-in cutoff."""
    return (
        bay.availability_start_at or event.setup_start_at,
        bay.availability_end_at or event.load_in_end_at,
    )


def runtime(session: Session, event: Event, bay: LoadingBay) -> dict:
    start, end = bay_window(event, bay)
    moment = now()
    closure = session.scalar(
        select(Unavailability).where(
            Unavailability.resource_id == bay.id,
            Unavailability.cleared_at.is_(None),
            Unavailability.start_at <= moment,
            (Unavailability.end_at.is_(None)) | (Unavailability.end_at > moment),
        )
    )
    return {
        "closed": closure is not None,
        "closed_until_at": closure.end_at if closure else None,
        "availability_start_at": start,
        "availability_end_at": end,
    }


@router.get("/venue")
def read_venue(
    event_id: uuid.UUID,
    principal: Principal = Depends(current_principal),
    session: Session = DbSession,
):
    event = member_event(session, principal, event_id)
    row = service.layout_row(session, event_id, "PUBLISHED")
    if row is None:
        raise not_found()
    bays = {
        str(bay.id): bay
        for bay in session.scalars(select(LoadingBay).where(LoadingBay.layout_version_id == row.id))
    }
    viewer = views.VendorViewer(session, event, principal)
    elements = []
    for element in row.geometry:
        item = dict(element)
        if item["id"] in bays:
            bay = bays[item["id"]]
            item["properties"] = {
                "allowed_vehicle_types": bay.allowed_vehicle_types,
                "active": bay.active,
            }
            item["runtime"] = runtime(session, event, bay)
        elif item["kind"] == "STALL" and principal.actor_type == "VENDOR":
            item["vendor_view"] = viewer.view(item["id"])
        elements.append(item)
    return {**service.document(row), "layout_version": row.version, "elements": elements}


@router.patch("/loading-bays/{bay_id}")
def change_bay_hours(
    event_id: uuid.UUID,
    bay_id: uuid.UUID,
    body: BayHours,
    principal: Principal = Depends(require_organiser),
    session: Session = DbSession,
):
    event = owned_event(session, principal, event_id, lock=True)
    if event.stage == "CLOSED":
        raise ApiError(409, "INVALID_TRANSITION", "A closed event cannot be changed.")
    require_revision(event, body.expected_revision)
    published = service.layout_row(session, event_id, "PUBLISHED")
    bay = published and session.get(LoadingBay, (published.id, bay_id))
    if not bay:
        raise not_found()
    for field in body.model_fields_set - {"expected_revision"}:
        setattr(bay, field, getattr(body, field))
    start, end = bay_window(event, bay)
    if start >= end:
        raise ApiError(422, "VALIDATION_ERROR", "The bay must open before it closes.")
    session.flush()
    changed(session, event, "BAY_HOURS_CHANGED", capacity=True)
    audit(session, principal, event.id, "loading_bay.hours_changed", bay.id)
    return {
        "id": bay.id,
        "event_id": event.id,
        "runtime": runtime(session, event, bay),
        "planning_revision": event.planning_revision,
    }


def unique_ids(ids: list) -> list[str]:
    return list(dict.fromkeys(str(ident) for ident in ids))


def check_volunteers(session: Session, event_id, *ids) -> None:
    for volunteer_id in ids:
        if volunteer_id:
            volunteer = session.get(Volunteer, volunteer_id)
            if volunteer is None or volunteer.event_id != event_id:
                raise not_found()


def zone_view(zone: Zone, principal: Principal, helpers: list | None = None) -> dict:
    view = {"id": zone.id, "event_id": zone.event_id, "name": zone.name}
    if helpers is not None:
        view["helpers"] = helpers
    if principal.actor_type == "ORGANISER":
        view |= {
            "primary_volunteer_id": zone.primary_volunteer_id,
            "general_volunteer_ids": zone.general_volunteer_ids,
            "created_at": zone.created_at,
            "updated_at": zone.updated_at,
        }
    return view


def open_event(session: Session, principal: Principal, event_id) -> Event:
    event = owned_event(session, principal, event_id, lock=True)
    if event.stage == "CLOSED":
        raise ApiError(409, "INVALID_TRANSITION", "A closed event cannot be changed.")
    return event


@router.post("/zones", status_code=201)
def create_zone(
    event_id: uuid.UUID,
    body: ZoneCreate,
    principal: Principal = Depends(require_organiser),
    session: Session = DbSession,
):
    open_event(session, principal, event_id)
    check_volunteers(session, event_id, body.primary_volunteer_id, *body.general_volunteer_ids)
    values = body.model_dump()
    values["general_volunteer_ids"] = unique_ids(body.general_volunteer_ids)
    zone = Zone(id=uuid.uuid4(), event_id=event_id, **values)
    session.add(zone)
    session.flush()
    audit(session, principal, event_id, "zone.created", zone.id)
    return zone_view(zone, principal)


@router.get("/zones")
def list_zones(
    event_id: uuid.UUID,
    principal: Principal = Depends(current_principal),
    session: Session = DbSession,
):
    member_event(session, principal, event_id)
    rows = session.scalars(
        select(Zone).where(Zone.event_id == event_id).order_by(Zone.name, Zone.id)
    )
    helpers = views.shared_helpers(session, principal)
    items = [zone_view(row, principal, helpers.get(row.id)) for row in rows]
    return {"items": items, "next_cursor": None}


@router.patch("/zones/{zone_id}")
def update_zone(
    event_id: uuid.UUID,
    zone_id: uuid.UUID,
    body: ZonePatch,
    principal: Principal = Depends(require_organiser),
    session: Session = DbSession,
):
    open_event(session, principal, event_id)
    zone = session.get(Zone, zone_id)
    if zone is None or zone.event_id != event_id:
        raise not_found()
    changes = body.model_dump(exclude_unset=True)
    if "name" in changes and changes["name"] is None:
        raise ApiError(422, "VALIDATION_ERROR", "name cannot be null.")
    check_volunteers(
        session,
        event_id,
        changes.get("primary_volunteer_id"),
        *(changes.get("general_volunteer_ids") or []),
    )
    if "general_volunteer_ids" in changes:
        changes["general_volunteer_ids"] = unique_ids(changes["general_volunteer_ids"] or [])
    for field, value in changes.items():
        setattr(zone, field, value)
    session.flush()
    audit(session, principal, event_id, "zone.updated", zone.id)
    return zone_view(zone, principal)
