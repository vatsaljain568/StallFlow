"""Database-backed job queue: claim with a lease, solve outside the transaction, then store."""

import logging
from datetime import timedelta

from sqlalchemy import or_, select

from app.core.config import Settings
from app.core.orm import now
from app.modules.events.models import Event
from app.modules.scheduling import service
from app.modules.scheduling.models import SchedulingJob
from app.modules.scheduling.snapshot import build
from app.modules.scheduling.solver import solve
from app.modules.scheduling.validator import validate

log = logging.getLogger("stallflow.worker")
MAX_ATTEMPTS = 3
LEASE = timedelta(seconds=60)


def claim(sessions):
    with sessions.begin() as session:
        job = session.scalar(
            select(SchedulingJob)
            .where(
                or_(
                    SchedulingJob.status == "QUEUED",
                    (SchedulingJob.status == "RUNNING") & (SchedulingJob.lease_until < now()),
                )
            )
            .order_by(SchedulingJob.created_at)
            .limit(1)
            .with_for_update(skip_locked=True)
        )
        if job is None:
            return None
        if job.attempts >= MAX_ATTEMPTS:
            job.status, job.error_code = "FAILED", "ATTEMPTS_EXHAUSTED"
            return job.id, None
        job.status, job.lease_until = "RUNNING", now() + LEASE
        job.attempts += 1
        return job.id, job.attempts


def locked(session, job_id, attempt):
    """The job and its locked event, if this worker still owns a current job."""
    job = session.get(SchedulingJob, job_id)
    event = session.scalar(select(Event).where(Event.id == job.event_id).with_for_update())
    session.refresh(job)
    if job.status != "RUNNING" or job.attempts != attempt:
        return None, None
    stale = event.planning_revision != job.target_revision
    if stale or event.stage not in service.PLANNING_STAGES:
        job.status = "STALE"
        return None, None
    return job, event


def process(sessions, settings: Settings, job_id, attempt) -> None:
    with sessions.begin() as session:
        job, event = locked(session, job_id, attempt)
        if job is None:
            return
        snapshot = build(session, event, now())
    result = solve(snapshot, settings.solver_time_limit_s)
    with sessions.begin() as session:
        job, event = locked(session, job_id, attempt)
        if job is None:
            return
        if result["solver_status"] not in ("OPTIMAL", "FEASIBLE"):
            job.status, job.error_code = "FAILED", result["solver_status"]
        elif validate(snapshot, result["assignments"]):
            job.status, job.error_code = "FAILED", "VALIDATION_FAILED"
        else:
            version = service.store(
                session,
                event,
                job.trigger,
                result["solver_status"],
                snapshot,
                result["assignments"],
            )
            job.status, job.proposal_id = "DONE", version.id


def run_once(sessions, settings: Settings) -> bool:
    claimed = claim(sessions)
    if claimed is None:
        return False
    job_id, attempt = claimed
    if attempt is None:
        return True
    try:
        process(sessions, settings, job_id, attempt)
    except Exception as error:  # the job must not be lost or left running
        log.error("scheduling job failed: %s", type(error).__name__)
        with sessions.begin() as session:
            job = session.get(SchedulingJob, job_id)
            job.status = "QUEUED" if attempt < MAX_ATTEMPTS else "FAILED"
            job.error_code = "SOLVER_ERROR"
    return True
