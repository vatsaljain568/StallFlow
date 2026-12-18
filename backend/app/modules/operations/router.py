import uuid
from datetime import UTC, datetime

from fastapi import APIRouter, Depends
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.core.orm import now
from app.modules.allocation.service import active_allocations
from app.modules.auth.principal import DbSession, Principal, current_principal, require_organiser
from app.modules.events.access import owned_event
from app.modules.operations import service
from app.modules.operations.models import (
    ActiveHelperAssignment,
    Disruption,
    UnloadingOperation,
    VendorReport,
)
from app.modules.operations.schemas import (
    CallIn,
    Correction,
    DisruptionIn,
    EtaIn,
    IssueIn,
    Notes,
    OperationRef,
    Retract,
)
from app.modules.participants.access import own_vendor
from app.modules.participants.models import Unavailability, Vendor, Volunteer
from app.modules.participants.router import is_available, vendor_view
from app.modules.scheduling.models import SchedulingJob
from app.modules.scheduling.router import assignment_view
from app.modules.scheduling.snapshot import published_plan, rows
from app.modules.venue.models import LoadingBay
from app.modules.venue.service import layout_row

router = APIRouter(prefix="/events/{event_id}", tags=["operations"])


@router.post("/vendors/{vendor_id}/eta")
def set_eta(
    event_id: uuid.UUID,
    vendor_id: uuid.UUID,
    body: EtaIn,
    principal: Principal = Depends(current_principal),
    session: Session = DbSession,
):
    event, vendor = own_vendor(session, principal, event_id, vendor_id, lock=True)
    outcome = service.set_eta(session, event, vendor, body.eta_at, principal, body.reason)
    return {
        "vendor": vendor_view(vendor),
        "planning_revision": event.planning_revision,
        "job_id": outcome.job_id,
    }


@router.post("/vendors/{vendor_id}/check-in")
def check_in(
    event_id: uuid.UUID,
    vendor_id: uuid.UUID,
    body: Notes,
    principal: Principal = Depends(current_principal),
    session: Session = DbSession,
):
    event, vendor = own_vendor(session, principal, event_id, vendor_id, lock=True)
    service.check_in(session, event, vendor, principal, body.notes)
    return vendor_view(vendor)


@router.post("/vendors/{vendor_id}/call")
def call_vendor(
    event_id: uuid.UUID,
    vendor_id: uuid.UUID,
    body: CallIn,
    principal: Principal = Depends(require_organiser),
    session: Session = DbSession,
):
    event = owned_event(session, principal, event_id, lock=True)
    _, vendor = own_vendor(session, principal, event_id, vendor_id, lock=True)
    return service.call(session, event, vendor, body.schedule_id, principal)


@router.post("/vendors/{vendor_id}/retract-call")
def retract_call(
    event_id: uuid.UUID,
    vendor_id: uuid.UUID,
    body: Retract,
    principal: Principal = Depends(require_organiser),
    session: Session = DbSession,
):
    event, vendor = own_vendor(session, principal, event_id, vendor_id, lock=True)
    service.retract(session, event, vendor, body.reason, principal)
    return vendor_view(vendor)


@router.post("/vendors/{vendor_id}/unloading/start")
def start_unloading(
    event_id: uuid.UUID,
    vendor_id: uuid.UUID,
    body: OperationRef,
    principal: Principal = Depends(require_organiser),
    session: Session = DbSession,
):
    event, vendor = own_vendor(session, principal, event_id, vendor_id, lock=True)
    return service.start(session, event, vendor, body.operation_id, principal)


@router.post("/vendors/{vendor_id}/unloading/finish")
def finish_unloading(
    event_id: uuid.UUID,
    vendor_id: uuid.UUID,
    body: OperationRef,
    principal: Principal = Depends(require_organiser),
    session: Session = DbSession,
):
    event, vendor = own_vendor(session, principal, event_id, vendor_id, lock=True)
    return service.finish(session, event, vendor, body.operation_id, principal)


@router.post("/vendors/{vendor_id}/ready")
def report_ready(
    event_id: uuid.UUID,
    vendor_id: uuid.UUID,
    body: Notes,
    principal: Principal = Depends(current_principal),
    session: Session = DbSession,
):
    event, vendor = own_vendor(session, principal, event_id, vendor_id, lock=True)
    service.ready(session, event, vendor, principal)
    return vendor_view(vendor)


@router.post("/vendors/{vendor_id}/corrections")
def correct_times(
    event_id: uuid.UUID,
    vendor_id: uuid.UUID,
    body: Correction,
    principal: Principal = Depends(require_organiser),
    session: Session = DbSession,
):
    event, vendor = own_vendor(session, principal, event_id, vendor_id, lock=True)
    service.correct(session, event, vendor, body, principal)
    return vendor_view(vendor)


@router.post("/disruptions")
def disrupt(
    event_id: uuid.UUID,
    body: DisruptionIn,
    principal: Principal = Depends(require_organiser),
    session: Session = DbSession,
):
    event = owned_event(session, principal, event_id, lock=True)
    return service.apply_disruption(session, event, body, principal)


@router.get("/disruptions")
def list_disruptions(
    event_id: uuid.UUID,
    principal: Principal = Depends(require_organiser),
    session: Session = DbSession,
):
    owned_event(session, principal, event_id)
    found = session.scalars(
        select(Disruption)
        .where(Disruption.event_id == event_id)
        .order_by(Disruption.created_at.desc(), Disruption.id)
        .limit(200)
    )
    return {
        "items": [
            {
                "id": d.id,
                "type": d.type,
                "target_id": d.target_id,
                "details": d.details,
                "affected_vendor_ids": d.affected_vendor_ids,
                "created_at": d.created_at,
            }
            for d in found
        ],
        "next_cursor": None,
    }


@router.post("/vendors/{vendor_id}/report-issue", status_code=201)
def report_issue(
    event_id: uuid.UUID,
    vendor_id: uuid.UUID,
    body: IssueIn,
    principal: Principal = Depends(current_principal),
    session: Session = DbSession,
):
    event, vendor = own_vendor(session, principal, event_id, vendor_id, lock=True)
    report = service.report_issue(session, event, vendor, body.description, principal)
    return {
        "id": report.id,
        "vendor_id": vendor.id,
        "description": report.description,
        "created_at": report.created_at,
    }


@router.get("/vendor-reports")
def list_reports(
    event_id: uuid.UUID,
    principal: Principal = Depends(require_organiser),
    session: Session = DbSession,
):
    owned_event(session, principal, event_id)
    found = session.execute(
        select(VendorReport, Vendor.name)
        .join(Vendor, Vendor.id == VendorReport.vendor_id)
        .where(VendorReport.event_id == event_id)
        .order_by(VendorReport.created_at.desc(), VendorReport.id)
    )
    return {
        "items": [
            {
                "id": report.id,
                "vendor_id": report.vendor_id,
                "vendor_name": name,
                "kind": report.kind,
                "assistance_request_id": report.assistance_request_id,
                "description": report.description,
                "created_at": report.created_at,
            }
            for report, name in found
        ],
        "next_cursor": None,
    }


@router.get("/operations")
def snapshot(
    event_id: uuid.UUID,
    principal: Principal = Depends(require_organiser),
    session: Session = DbSession,
):
    event = owned_event(session, principal, event_id)
    moment = now()
    plan = published_plan(session, event_id)
    published = rows(session, plan.id) if plan else []
    slots = {row.vendor_id: assignment_view(row, helpers) for row, helpers in published}
    stalls = {a.vendor_id: a.stall_id for a in active_allocations(session, event_id)}
    vendors = [
        v
        for v in session.scalars(
            select(Vendor).where(Vendor.event_id == event_id).order_by(Vendor.name, Vendor.id)
        )
        if v.id in stalls
    ]
    counts: dict = {}
    for vendor in vendors:
        counts[vendor.status] = counts.get(vendor.status, 0) + 1
    classes = [a["classification"] for a in slots.values()]
    operations = list(
        session.scalars(
            select(UnloadingOperation).where(
                UnloadingOperation.event_id == event_id,
                UnloadingOperation.state.in_(service.ACTIVE_STATES),
            )
        )
    )
    held = {
        h.volunteer_id
        for h in session.scalars(
            select(ActiveHelperAssignment).where(
                ActiveHelperAssignment.event_id == event_id,
                ActiveHelperAssignment.state != "RELEASED",
            )
        )
    }
    layout = layout_row(session, event_id, "PUBLISHED")
    bays = []
    for bay in session.scalars(
        select(LoadingBay)
        .where(LoadingBay.layout_version_id == (layout.id if layout else None))
        .order_by(LoadingBay.code)
    ):
        closure = session.scalar(
            select(Unavailability).where(
                Unavailability.resource_id == bay.id,
                Unavailability.cleared_at.is_(None),
                Unavailability.start_at <= moment,
                (Unavailability.end_at.is_(None)) | (Unavailability.end_at > moment),
            )
        )
        busy = next((o.id for o in operations if o.bay_id == bay.id), None)
        bays.append(
            {
                "bay_id": bay.id,
                "code": bay.code,
                "active": bay.active,
                "closed": closure is not None,
                "closed_until_at": closure.end_at if closure else None,
                "availability_start_at": bay.availability_start_at or event.setup_start_at,
                "availability_end_at": bay.availability_end_at or event.load_in_end_at,
                "operation_id": busy,
            }
        )
    volunteers = [
        {
            "volunteer_id": v.id,
            "name": v.name,
            "on_shift": bool(
                v.active and v.shift_start_at and v.shift_start_at <= moment < v.shift_end_at
            ),
            "available": is_available(session, v),
            "busy": v.id in held,
        }
        for v in session.scalars(
            select(Volunteer).where(Volunteer.event_id == event_id).order_by(Volunteer.name)
        )
    ]
    job = session.scalar(
        select(SchedulingJob)
        .where(SchedulingJob.event_id == event_id)
        .order_by(SchedulingJob.created_at.desc())
        .limit(1)
    )
    return {
        "event_id": event.id,
        "stage": event.stage,
        "planning_revision": event.planning_revision,
        "server_time": moment.astimezone(UTC) if isinstance(moment, datetime) else moment,
        "counts": {
            "vendors_by_status": counts,
            "ready_count": counts.get("READY", 0),
        },
        "forecast": {
            "on_time_count": classes.count("ON_TIME"),
            "late_count": classes.count("LATE"),
            "unscheduled_count": classes.count("UNSCHEDULED"),
        },
        "vendors": [
            {
                "vendor_id": v.id,
                "name": v.name,
                "status": v.status,
                "stall_id": stalls[v.id],
                "checked_in_at": v.checked_in_at,
                "ready_at": v.ready_at,
                "assignment": slots.get(v.id),
            }
            for v in vendors
        ],
        "bays": bays,
        "volunteers": volunteers,
        "active_operations": [service.operation_view(session, op) for op in operations],
        "published_schedule": {"id": plan.id, "number": plan.number} if plan else None,
        "latest_job": (
            {
                "id": job.id,
                "status": job.status,
                "trigger": job.cause or job.trigger,
                "target_revision": job.target_revision,
                "proposal_id": job.proposal_id,
                "error_code": job.error_code,
            }
            if job
            else None
        ),
        "setup_issue_report_count": len(
            list(
                session.scalars(
                    select(VendorReport.id).where(
                        VendorReport.event_id == event_id, VendorReport.kind == "SETUP_ISSUE"
                    )
                )
            )
        ),
    }
