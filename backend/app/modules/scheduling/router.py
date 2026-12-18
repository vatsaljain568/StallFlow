import uuid

from fastapi import APIRouter, Depends
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.core.errors import ApiError
from app.core.idempotency import idempotency_key, once
from app.core.orm import audit, now
from app.modules.allocation.service import active_allocations
from app.modules.auth.principal import DbSession, Principal, current_principal, require_organiser
from app.modules.events.access import not_found, owned_event, require_revision, require_stage
from app.modules.participants.access import own_vendor, own_volunteer
from app.modules.participants.models import Vendor
from app.modules.scheduling import service
from app.modules.scheduling.models import ScheduleVersion, SchedulingJob
from app.modules.scheduling.schemas import Ack, GenerateIn, ManualIn, PublishPlan
from app.modules.scheduling.snapshot import published_plan, rows
from app.modules.venue.models import LoadingBay, Stall

router = APIRouter(prefix="/events/{event_id}", tags=["scheduling"])


def assignment_view(row, helpers) -> dict:
    return {
        "vendor_id": row.vendor_id,
        "bay_id": row.bay_id,
        "volunteer_ids": helpers,
        "recommended_arrival_at": row.recommended_arrival_at,
        "unload_start_at": row.unload_start_at,
        "unload_end_at": row.unload_end_at,
        "estimated_ready_at": row.estimated_ready_at,
        "classification": row.classification,
        "reason_codes": row.reason_codes,
        "validity": row.validity,
        "stale_reason": row.stale_reason,
        "acknowledged_at": row.acknowledged_at,
    }


def version_view(event, version: ScheduleVersion) -> dict:
    return {
        "id": version.id,
        "event_id": version.event_id,
        "number": version.number,
        "kind": version.kind,
        "base_revision": version.base_revision,
        "current_revision": event.planning_revision,
        "status": version.status,
        "solver_status": version.solver_status,
        "metrics": version.metrics,
        "created_at": version.created_at,
        "published_at": version.published_at,
    }


def diff(session: Session, event_id, version: ScheduleVersion) -> list[dict]:
    live = published_plan(session, event_id)
    if not live or live.id == version.id:
        return []
    before = {row.vendor_id: assignment_view(row, h) for row, h in rows(session, live.id)}
    changes = []
    for row, helpers in rows(session, version.id):
        new, old = assignment_view(row, helpers), before.get(row.vendor_id, {})
        fields = [
            name
            for name in ("bay_id", "unload_start_at", "unload_end_at", "volunteer_ids")
            if new[name] != old.get(name)
        ]
        if fields:
            changes.append({"vendor_id": row.vendor_id, "changed_fields": fields})
    return changes


def detail(session: Session, event, version: ScheduleVersion) -> dict:
    return version_view(event, version) | {
        "assignments": [assignment_view(row, h) for row, h in rows(session, version.id)],
        "diff": diff(session, event.id, version),
    }


def job_view(job: SchedulingJob) -> dict:
    return {
        "job_id": job.id,
        "event_id": job.event_id,
        "status": job.status,
        "trigger": job.trigger,
        "target_revision": job.target_revision,
        "proposal_id": job.proposal_id,
        "error_code": job.error_code,
        "created_at": job.created_at,
    }


@router.post("/schedules/generate", status_code=202)
def generate(
    event_id: uuid.UUID,
    body: GenerateIn,
    principal: Principal = Depends(require_organiser),
    session: Session = DbSession,
):
    event = owned_event(session, principal, event_id, lock=True)
    require_stage(event, *service.PLANNING_STAGES)
    require_revision(event, body.expected_revision)
    job = session.scalar(
        select(SchedulingJob).where(
            SchedulingJob.event_id == event.id,
            SchedulingJob.target_revision == event.planning_revision,
            SchedulingJob.status.in_(("QUEUED", "RUNNING")),
        )
    )
    if job is None:
        job = SchedulingJob(
            id=uuid.uuid4(),
            event_id=event.id,
            target_revision=event.planning_revision,
            trigger=body.kind,
        )
        session.add(job)
        session.flush()
        audit(session, principal, event.id, "schedule.requested", job.id)
    return job_view(job)


@router.get("/schedule-jobs")
def list_jobs(
    event_id: uuid.UUID,
    status: str | None = None,
    principal: Principal = Depends(require_organiser),
    session: Session = DbSession,
):
    owned_event(session, principal, event_id)
    query = select(SchedulingJob).where(SchedulingJob.event_id == event_id)
    if status:
        query = query.where(SchedulingJob.status == status)
    jobs = session.scalars(query.order_by(SchedulingJob.created_at.desc()))
    return {"items": [job_view(job) for job in jobs], "next_cursor": None}


@router.get("/schedule-jobs/{job_id}")
def read_job(
    event_id: uuid.UUID,
    job_id: uuid.UUID,
    principal: Principal = Depends(require_organiser),
    session: Session = DbSession,
):
    owned_event(session, principal, event_id)
    job = session.get(SchedulingJob, job_id)
    if job is None or job.event_id != event_id:
        raise not_found()
    return job_view(job)


@router.get("/schedules")
def list_schedules(
    event_id: uuid.UUID,
    principal: Principal = Depends(require_organiser),
    session: Session = DbSession,
):
    event = owned_event(session, principal, event_id)
    versions = session.scalars(
        select(ScheduleVersion)
        .where(ScheduleVersion.event_id == event_id)
        .order_by(ScheduleVersion.number.desc())
    )
    return {"items": [version_view(event, v) for v in versions], "next_cursor": None}


@router.get("/schedules/published")
def read_published(
    event_id: uuid.UUID,
    principal: Principal = Depends(require_organiser),
    session: Session = DbSession,
):
    event = owned_event(session, principal, event_id)
    plan = published_plan(session, event_id)
    return {"schedule": detail(session, event, plan) if plan else None}


@router.get("/schedules/{schedule_id}")
def read_schedule(
    event_id: uuid.UUID,
    schedule_id: uuid.UUID,
    principal: Principal = Depends(require_organiser),
    session: Session = DbSession,
):
    event = owned_event(session, principal, event_id)
    return detail(session, event, service.find(session, event_id, schedule_id))


@router.post("/schedules/manual-proposal", status_code=201)
def manual_proposal(
    event_id: uuid.UUID,
    body: ManualIn,
    principal: Principal = Depends(require_organiser),
    session: Session = DbSession,
):
    event = owned_event(session, principal, event_id, lock=True)
    version = service.manual(
        session, event, body.expected_revision, body.base_schedule_id, body.changes
    )
    audit(session, principal, event.id, "schedule.manual_proposal", version.id)
    return detail(session, event, version)


@router.post("/schedules/{schedule_id}/publish")
def publish_schedule(
    event_id: uuid.UUID,
    schedule_id: uuid.UUID,
    body: PublishPlan,
    key: str = Depends(idempotency_key),
    principal: Principal = Depends(require_organiser),
    session: Session = DbSession,
):
    event = owned_event(session, principal, event_id, lock=True)

    def action():
        result = service.publish(session, event, schedule_id, body.expected_revision)
        audit(session, principal, event.id, "schedule.published", schedule_id)
        return result

    payload = {"schedule_id": schedule_id, **body.model_dump()}
    return once(session, principal, event.id, "schedules.publish", key, payload, action)


def vendor_assignment(session: Session, event_id, vendor: Vendor):
    plan = published_plan(session, event_id)
    if plan:
        for row, helpers in rows(session, plan.id):
            if row.vendor_id == vendor.id:
                return plan, row, helpers
    return plan, None, []


@router.get("/vendors/{vendor_id}/schedule")
def vendor_schedule(
    event_id: uuid.UUID,
    vendor_id: uuid.UUID,
    principal: Principal = Depends(current_principal),
    session: Session = DbSession,
):
    event, vendor = own_vendor(session, principal, event_id, vendor_id)
    plan, row, helpers = vendor_assignment(session, event_id, vendor)
    assignment = None
    if row:
        assignment = assignment_view(row, helpers)
        del assignment["volunteer_ids"]
        bay = row.bay_id and session.get(LoadingBay, (row.layout_version_id, row.bay_id))
        assignment |= {"helper_count": len(helpers), "bay_code": bay.code if bay else None}
    return {
        "schedule_id": plan.id if row else None,
        "number": plan.number if plan else None,
        "published_at": plan.published_at if plan else None,
        "current_revision": event.planning_revision,
        "assignment": assignment,
    }


@router.post("/vendors/{vendor_id}/schedule/ack")
def acknowledge(
    event_id: uuid.UUID,
    vendor_id: uuid.UUID,
    body: Ack,
    principal: Principal = Depends(current_principal),
    session: Session = DbSession,
):
    _, vendor = own_vendor(session, principal, event_id, vendor_id, lock=True)
    plan, row, _ = vendor_assignment(session, event_id, vendor)
    if not row or plan.id != body.schedule_id or row.validity != "VALID":
        raise ApiError(409, "STALE_ASSIGNMENT", "That slot is no longer current.")
    row.acknowledged_at = row.acknowledged_at or now()
    return {"schedule_id": plan.id, "acknowledged_at": row.acknowledged_at}


@router.get("/volunteers/{volunteer_id}/tasks")
def volunteer_tasks(
    event_id: uuid.UUID,
    volunteer_id: uuid.UUID,
    state: str | None = None,
    principal: Principal = Depends(current_principal),
    session: Session = DbSession,
):
    _, volunteer = own_volunteer(session, principal, event_id, volunteer_id)
    plan = published_plan(session, event_id)
    items = []
    # Live operations (Task 6) add CURRENT and PAST tasks.
    if plan and state in (None, "UPCOMING", "ALL"):
        stalls = {
            a.vendor_id: (a.stall_id, a.layout_version_id)
            for a in active_allocations(session, event_id)
        }
        for row, helpers in rows(session, plan.id):
            if str(volunteer.id) not in helpers or row.vendor_id not in stalls:
                continue
            stall_id, layout_id = stalls[row.vendor_id]
            items.append(
                {
                    "task_id": row.id,
                    "type": "UNLOADING",
                    "state": "PLANNED",
                    "vendor_id": row.vendor_id,
                    "vendor_name": session.get(Vendor, row.vendor_id).name,
                    "stall_id": stall_id,
                    "stall_code": session.get(Stall, (layout_id, stall_id)).code,
                    "bay_id": row.bay_id,
                    "bay_code": session.get(LoadingBay, (row.layout_version_id, row.bay_id)).code,
                    "start_at": row.unload_start_at,
                    "end_at": row.unload_end_at,
                    "operation_id": None,
                    "assistance_request_id": None,
                    "category": None,
                    "priority": None,
                    "description": None,
                    "validity": row.validity,
                }
            )
    return {"items": items, "next_cursor": None}
