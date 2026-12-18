"""Benchmark queue: claim with a lease, simulate outside the transaction, then store."""

import logging
from datetime import timedelta

from sqlalchemy import or_, select

from app.core.config import Settings
from app.core.orm import now
from app.modules.analytics import benchmark
from app.modules.analytics.models import BenchmarkRun

log = logging.getLogger("stallflow.worker")
MAX_ATTEMPTS = 2
LEASE = timedelta(minutes=5)


def claim(sessions):
    with sessions.begin() as session:
        run = session.scalar(
            select(BenchmarkRun)
            .where(
                or_(
                    BenchmarkRun.status == "QUEUED",
                    (BenchmarkRun.status == "RUNNING") & (BenchmarkRun.lease_until < now()),
                )
            )
            .order_by(BenchmarkRun.created_at, BenchmarkRun.id)
            .limit(1)
            .with_for_update(skip_locked=True)
        )
        if run is None:
            return None
        if run.attempts >= MAX_ATTEMPTS:
            run.status, run.error_code, run.completed_at = "FAILED", "ATTEMPTS_EXHAUSTED", now()
            return run.id, None, None
        run.status, run.lease_until = "RUNNING", now() + LEASE
        run.attempts += 1
        return run.id, run.attempts, (run.seed, run.scenario, run.inputs.get("params"))


def run_once(sessions, settings: Settings) -> bool:
    claimed = claim(sessions)
    if claimed is None:
        return False
    run_id, attempt, recipe = claimed
    if attempt is None:
        return True
    try:
        seed, scenario, params = recipe
        results = benchmark.simulate(seed, scenario, settings.solver_time_limit_s, params)
        failure = None
    except Exception as error:  # the run must not be lost or left running
        log.error("benchmark failed: %s", type(error).__name__)
        results, failure = None, "BENCHMARK_ERROR"
    with sessions.begin() as session:
        run = session.get(BenchmarkRun, run_id)
        if run is None or run.status != "RUNNING" or run.attempts != attempt:
            return True
        if failure is None:
            run.status, run.results, run.completed_at = "DONE", results, now()
        elif attempt < MAX_ATTEMPTS:
            run.status, run.error_code = "QUEUED", failure
        else:
            run.status, run.error_code, run.completed_at = "FAILED", failure, now()
    return True
