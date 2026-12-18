import hashlib
import uuid
from typing import Annotated

from fastapi import APIRouter, Depends, File, Form, Header, Response, UploadFile
from sqlalchemy import or_, select, update
from sqlalchemy.orm import Session

from app.core.errors import ApiError
from app.core.idempotency import once
from app.core.orm import audit, now
from app.modules.allocation import service as allocation
from app.modules.assistance.service import helper_changed
from app.modules.auth.principal import DbSession, Principal, current_principal, require_organiser
from app.modules.events.access import not_found, owned_event, require_revision, require_stage
from app.modules.events.models import Event
from app.modules.participants import importer
from app.modules.participants.access import own_vendor, own_volunteer
from app.modules.participants.models import Unavailability, Vendor, Volunteer
from app.modules.participants.schemas import (
    CONTACT,
    Availability,
    Reason,
    Reinstate,
    Respond,
    VendorCreate,
    VendorOut,
    VendorPatch,
    VolunteerCreate,
    VolunteerOut,
    VolunteerPatch,
)
from app.modules.scheduling.service import changed, retire_assignment
from app.modules.venue.models import Zone

router = APIRouter(prefix="/events/{event_id}", tags=["participants"])


def bump(event: Event) -> None:
    """Anything that changes a plan input makes older previews stale."""
    event.planning_revision += 1


def vendor_view(vendor: Vendor) -> VendorOut:
    return VendorOut.model_validate(vendor)


@router.post("/vendors", status_code=201)
def create_vendor(
    event_id: uuid.UUID,
    body: VendorCreate,
    principal: Principal = Depends(require_organiser),
    session: Session = DbSession,
) -> VendorOut:
    event = owned_event(session, principal, event_id, lock=True)
    require_stage(event, "DRAFT", "ONBOARDING")
    vendor = Vendor(id=uuid.uuid4(), event_id=event.id, **body.model_dump())
    session.add(vendor)
    session.flush()
    bump(event)
    audit(session, principal, event.id, "vendor.created", vendor.id)
    return vendor_view(vendor)


@router.get("/vendors/import/template")
def import_template(
    event_id: uuid.UUID,
    principal: Principal = Depends(require_organiser),
    session: Session = DbSession,
):
    owned_event(session, principal, event_id)
    return Response(
        importer.template(),
        media_type="text/csv",
        headers={"Content-Disposition": 'attachment; filename="vendors-template.csv"'},
    )


@router.post("/vendors/import")
def import_vendors(
    event_id: uuid.UUID,
    file: Annotated[UploadFile, File()],
    commit: Annotated[bool, Form()] = False,
    key: Annotated[str | None, Header(alias="Idempotency-Key", max_length=200)] = None,
    principal: Principal = Depends(require_organiser),
    session: Session = DbSession,
):
    """Preview a vendor CSV, or create every vendor in it. One bad row blocks the commit."""
    if commit and not key:
        raise ApiError(422, "VALIDATION_ERROR", "A commit needs an Idempotency-Key header.")
    event = owned_event(session, principal, event_id, lock=commit)
    require_stage(event, "DRAFT", "ONBOARDING")
    raw = file.file.read(importer.MAX_BYTES + 1)
    existing = set(session.scalars(select(Vendor.name).where(Vendor.event_id == event.id)))
    report = importer.check_file(raw, existing)
    vendors = report.pop("vendors")
    shown = {**report, "committed": False}
    if not commit:
        return shown

    def action():
        if report["errors"]:
            raise ApiError(
                422,
                "IMPORT_HAS_ERRORS",
                "Nothing was imported. Fix the rows listed and try again.",
                report,
            )
        created = []
        for body in vendors:
            vendor = Vendor(id=uuid.uuid4(), event_id=event.id, **body.model_dump())
            session.add(vendor)
            created.append(vendor.id)
            audit(session, principal, event.id, "vendor.created", vendor.id, source="csv")
        session.flush()
        bump(event)
        return {**shown, "committed": True, "created": created}

    payload = {"sha256": hashlib.sha256(raw).hexdigest(), "commit": True}
    return once(session, principal, event.id, "vendors.import", key, payload, action)


@router.get("/vendors")
def list_vendors(
    event_id: uuid.UUID,
    status: str | None = None,
    category: str | None = None,
    principal: Principal = Depends(require_organiser),
    session: Session = DbSession,
):
    owned_event(session, principal, event_id)
    query = select(Vendor).where(Vendor.event_id == event_id)
    if status:
        query = query.where(Vendor.status == status)
    if category:
        query = query.where(Vendor.category == category)
    rows = session.scalars(query.order_by(Vendor.name, Vendor.id))
    return {"items": [vendor_view(row) for row in rows], "next_cursor": None}


@router.get("/vendors/{vendor_id}")
def read_vendor(
    event_id: uuid.UUID,
    vendor_id: uuid.UUID,
    principal: Principal = Depends(current_principal),
    session: Session = DbSession,
) -> VendorOut:
    _, vendor = own_vendor(session, principal, event_id, vendor_id)
    return vendor_view(vendor)


@router.patch("/vendors/{vendor_id}")
def update_vendor(
    event_id: uuid.UUID,
    vendor_id: uuid.UUID,
    body: VendorPatch,
    principal: Principal = Depends(current_principal),
    session: Session = DbSession,
) -> VendorOut:
    event, vendor = own_vendor(session, principal, event_id, vendor_id, lock=True)
    if event.stage == "CLOSED":
        raise ApiError(409, "INVALID_TRANSITION", "A closed event cannot be changed.")
    changes = body.model_dump(exclude_unset=True)
    changes = {k: v for k, v in changes.items() if getattr(vendor, k) != v}
    material = changes.keys() - CONTACT - {"name"}
    if changes.keys() - CONTACT:
        require_stage(event, "DRAFT", "ONBOARDING")
    for field, value in changes.items():
        setattr(vendor, field, value)
    session.flush()
    if material:
        from app.modules.auction import service as auction

        auction.protect_premium(session, event, vendor)
        bump(event)
    if changes:
        audit(session, principal, event.id, "vendor.updated", vendor.id, fields=sorted(changes))
    return vendor_view(vendor)


def move(
    session, principal, event, vendor, status: str, action: str, capacity=False, **details
) -> VendorOut:
    vendor.status, vendor.status_updated_at = status, now()
    session.flush()
    changed(session, event, action.upper().replace(".", "_"), capacity)
    audit(session, principal, event.id, action, vendor.id, **details)
    return vendor_view(vendor)


def refuse(vendor: Vendor, action: str) -> ApiError:
    return ApiError(409, "INVALID_TRANSITION", f"A {vendor.status} vendor cannot {action}.")


@router.post("/vendors/{vendor_id}/respond")
def respond(
    event_id: uuid.UUID,
    vendor_id: uuid.UUID,
    body: Respond,
    principal: Principal = Depends(current_principal),
    session: Session = DbSession,
) -> VendorOut:
    event, vendor = own_vendor(session, principal, event_id, vendor_id, lock=True)
    target = "CONFIRMED" if body.accepted else "DECLINED"
    if vendor.status == target:
        return vendor_view(vendor)
    if body.accepted:
        require_stage(event, "DRAFT", "ONBOARDING")
        if vendor.status not in ("INVITED", "DECLINED"):
            raise refuse(vendor, "accept")
    elif vendor.status != "INVITED":
        raise refuse(vendor, "decline; cancel instead")
    return move(session, principal, event, vendor, target, "vendor.responded")


@router.post("/vendors/{vendor_id}/cancel")
def cancel(
    event_id: uuid.UUID,
    vendor_id: uuid.UUID,
    body: Reason,
    principal: Principal = Depends(current_principal),
    session: Session = DbSession,
) -> VendorOut:
    event, vendor = own_vendor(session, principal, event_id, vendor_id, lock=True)
    if event.stage == "CLOSED" or vendor.status not in (
        "CONFIRMED",
        "ALLOCATED",
        "SCHEDULED",
        "WAITING",
    ):
        raise refuse(vendor, "cancel")
    allocation.release(session, vendor)
    retire_assignment(session, event, vendor.id, "VENDOR_CANCELLED")
    return move(
        session,
        principal,
        event,
        vendor,
        "CANCELLED",
        "vendor.cancelled",
        capacity=True,
        reason=body.reason,
    )


@router.post("/vendors/{vendor_id}/no-show")
def no_show(
    event_id: uuid.UUID,
    vendor_id: uuid.UUID,
    body: Reason,
    principal: Principal = Depends(require_organiser),
    session: Session = DbSession,
) -> VendorOut:
    event, vendor = own_vendor(session, principal, event_id, vendor_id, lock=True)
    if event.stage == "CLOSED" or vendor.status not in ("ALLOCATED", "SCHEDULED"):
        raise refuse(vendor, "be marked as a no-show")
    allocation.release(session, vendor)
    retire_assignment(session, event, vendor.id, "NO_SHOW")
    return move(
        session,
        principal,
        event,
        vendor,
        "NO_SHOW",
        "vendor.no_show",
        capacity=True,
        reason=body.reason,
    )


@router.post("/vendors/{vendor_id}/reinstate")
def reinstate(
    event_id: uuid.UUID,
    vendor_id: uuid.UUID,
    body: Reinstate,
    principal: Principal = Depends(require_organiser),
    session: Session = DbSession,
) -> VendorOut:
    event, vendor = own_vendor(session, principal, event_id, vendor_id, lock=True)
    require_revision(event, body.expected_revision)
    if event.stage == "CLOSED" or vendor.status != "NO_SHOW":
        raise refuse(vendor, "be reinstated")
    allocation.reassign(session, vendor, body.stall_id)
    return move(
        session,
        principal,
        event,
        vendor,
        "ALLOCATED",
        "vendor.reinstated",
        capacity=True,
        reason=body.reason,
    )


def is_available(session: Session, volunteer: Volunteer) -> bool:
    moment = now()
    return not session.scalar(
        select(Unavailability.id)
        .where(
            Unavailability.resource_id == volunteer.id,
            Unavailability.cleared_at.is_(None),
            Unavailability.start_at <= moment,
            or_(Unavailability.end_at.is_(None), Unavailability.end_at > moment),
        )
        .limit(1)
    )


def volunteer_view(session: Session, volunteer: Volunteer) -> VolunteerOut:
    result = VolunteerOut.model_validate(volunteer)
    result.available = is_available(session, volunteer)
    return result


def check_zone(session: Session, event_id, zone_id) -> None:
    if zone_id:
        zone = session.get(Zone, zone_id)
        if zone is None or zone.event_id != event_id:
            raise not_found()


def open_event(session, principal, event_id) -> Event:
    event = owned_event(session, principal, event_id, lock=True)
    if event.stage == "CLOSED":
        raise ApiError(409, "INVALID_TRANSITION", "A closed event cannot be changed.")
    return event


@router.post("/volunteers", status_code=201)
def create_volunteer(
    event_id: uuid.UUID,
    body: VolunteerCreate,
    principal: Principal = Depends(require_organiser),
    session: Session = DbSession,
) -> VolunteerOut:
    event = open_event(session, principal, event_id)
    check_zone(session, event_id, body.zone_id)
    volunteer = Volunteer(id=uuid.uuid4(), event_id=event.id, **body.model_dump())
    session.add(volunteer)
    session.flush()
    changed(session, event, "VOLUNTEER_ADDED", capacity=True)
    audit(session, principal, event.id, "volunteer.created", volunteer.id)
    return volunteer_view(session, volunteer)


@router.get("/volunteers")
def list_volunteers(
    event_id: uuid.UUID,
    principal: Principal = Depends(require_organiser),
    session: Session = DbSession,
):
    owned_event(session, principal, event_id)
    rows = session.scalars(
        select(Volunteer)
        .where(Volunteer.event_id == event_id)
        .order_by(Volunteer.name, Volunteer.id)
    )
    return {"items": [volunteer_view(session, row) for row in rows], "next_cursor": None}


@router.get("/volunteers/{volunteer_id}")
def read_volunteer(
    event_id: uuid.UUID,
    volunteer_id: uuid.UUID,
    principal: Principal = Depends(current_principal),
    session: Session = DbSession,
) -> VolunteerOut:
    _, volunteer = own_volunteer(session, principal, event_id, volunteer_id)
    return volunteer_view(session, volunteer)


@router.patch("/volunteers/{volunteer_id}")
def update_volunteer(
    event_id: uuid.UUID,
    volunteer_id: uuid.UUID,
    body: VolunteerPatch,
    principal: Principal = Depends(require_organiser),
    session: Session = DbSession,
) -> VolunteerOut:
    event = open_event(session, principal, event_id)
    _, volunteer = own_volunteer(session, principal, event_id, volunteer_id)
    changes = body.model_dump(exclude_unset=True)
    nullable = {"zone_id", "contact_phone", "shift_start_at", "shift_end_at"}
    if any(value is None and key not in nullable for key, value in changes.items()):
        raise ApiError(422, "VALIDATION_ERROR", "That field cannot be null.")
    check_zone(session, event_id, changes.get("zone_id"))
    for field, value in changes.items():
        setattr(volunteer, field, value)
    start, end = volunteer.shift_start_at, volunteer.shift_end_at
    if start and end and start >= end:
        raise ApiError(422, "VALIDATION_ERROR", "The shift must start before it ends.")
    session.flush()
    changed(session, event, "VOLUNTEER_CHANGED", capacity=True)
    audit(session, principal, event.id, "volunteer.updated", volunteer.id, fields=sorted(changes))
    return volunteer_view(session, volunteer)


@router.post("/volunteers/{volunteer_id}/availability")
def set_availability(
    event_id: uuid.UUID,
    volunteer_id: uuid.UUID,
    body: Availability,
    principal: Principal = Depends(current_principal),
    session: Session = DbSession,
) -> VolunteerOut:
    event, volunteer = own_volunteer(session, principal, event_id, volunteer_id, lock=True)
    if event.stage == "CLOSED":
        raise ApiError(409, "INVALID_TRANSITION", "A closed event cannot be changed.")
    moment = now()
    if body.until_at and body.until_at <= moment:
        raise ApiError(422, "VALIDATION_ERROR", "until_at must be in the future.")
    session.execute(
        update(Unavailability)
        .where(Unavailability.resource_id == volunteer.id, Unavailability.cleared_at.is_(None))
        .values(cleared_at=moment)
    )
    if not body.available:
        session.add(
            Unavailability(
                event_id=event.id,
                resource_type="VOLUNTEER",
                resource_id=volunteer.id,
                start_at=moment,
                end_at=body.until_at,
                reason=body.reason,
            )
        )
    session.flush()
    changed(session, event, "VOLUNTEER_AVAILABILITY", capacity=True)
    helper_changed(session, event, volunteer, body.available)
    audit(session, principal, event.id, "volunteer.availability", volunteer.id)
    return volunteer_view(session, volunteer)
