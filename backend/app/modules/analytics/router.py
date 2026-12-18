import csv
import io
import uuid

from fastapi import APIRouter, Depends
from fastapi.responses import Response
from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app.core.errors import ApiError
from app.core.orm import audit
from app.modules.analytics import service
from app.modules.analytics.models import BenchmarkRun
from app.modules.analytics.schemas import BenchmarkIn
from app.modules.auth.principal import DbSession, Principal, require_organiser
from app.modules.events.access import not_found, owned_event

router = APIRouter(prefix="/events/{event_id}", tags=["analytics"])
MAX_WAITING_RUNS = 5


@router.get("/analytics")
def analytics(
    event_id: uuid.UUID,
    principal: Principal = Depends(require_organiser),
    session: Session = DbSession,
):
    return service.report(session, owned_event(session, principal, event_id))


def summary(run: BenchmarkRun) -> dict:
    return {
        "run_id": run.id,
        "seed": run.seed,
        "scenario": run.scenario,
        "status": run.status,
        "created_at": run.created_at,
        "completed_at": run.completed_at,
    }


def find(session: Session, event_id, run_id) -> BenchmarkRun:
    run = session.get(BenchmarkRun, run_id)
    if run is None or run.event_id != event_id:
        raise not_found()
    return run


@router.post("/benchmark", status_code=202)
def start_benchmark(
    event_id: uuid.UUID,
    body: BenchmarkIn,
    principal: Principal = Depends(require_organiser),
    session: Session = DbSession,
):
    event = owned_event(session, principal, event_id, lock=True)
    if not event.is_synthetic:
        raise ApiError(403, "NOT_SYNTHETIC", "Benchmarks run only on synthetic events.")
    waiting = session.scalar(
        select(func.count())
        .select_from(BenchmarkRun)
        .where(BenchmarkRun.event_id == event.id, BenchmarkRun.status.in_(("QUEUED", "RUNNING")))
    )
    if waiting >= MAX_WAITING_RUNS:
        raise ApiError(409, "TOO_MANY_RUNS", "Wait for the queued benchmark runs to finish.")
    run = BenchmarkRun(
        id=uuid.uuid4(), event_id=event.id, seed=body.seed, scenario=body.scenario, inputs={}
    )
    session.add(run)
    session.flush()
    audit(session, principal, event.id, "benchmark.requested", run.id, seed=body.seed)
    return summary(run)


@router.get("/benchmark")
def list_benchmarks(
    event_id: uuid.UUID,
    principal: Principal = Depends(require_organiser),
    session: Session = DbSession,
):
    owned_event(session, principal, event_id)
    runs = session.scalars(
        select(BenchmarkRun)
        .where(BenchmarkRun.event_id == event_id)
        .order_by(BenchmarkRun.created_at.desc(), BenchmarkRun.id)
    )
    return {"items": [summary(r) for r in runs], "next_cursor": None}


@router.get("/benchmark/{run_id}")
def get_benchmark(
    event_id: uuid.UUID,
    run_id: uuid.UUID,
    principal: Principal = Depends(require_organiser),
    session: Session = DbSession,
):
    owned_event(session, principal, event_id)
    run = find(session, event_id, run_id)
    return {**summary(run), "error_code": run.error_code, "results": run.results}


@router.get("/benchmark/{run_id}/export.csv")
def export_benchmark(
    event_id: uuid.UUID,
    run_id: uuid.UUID,
    principal: Principal = Depends(require_organiser),
    session: Session = DbSession,
):
    owned_event(session, principal, event_id)
    run = find(session, event_id, run_id)
    if run.status != "DONE":
        raise ApiError(409, "INVALID_TRANSITION", "The benchmark has not finished.")
    out = io.StringIO()
    writer = csv.writer(out, lineterminator="\n")
    writer.writerow(["metric", "fcfs", "cp_sat", "better"])
    for row in run.results["comparison"]:
        writer.writerow([row["metric"], row["fcfs"], row["cp_sat"], row["better"]])
    return Response(out.getvalue(), media_type="text/csv")
