"""Things that must survive a restart or a bad deploy: migrations both ways and crashed workers."""

from alembic import command
from sqlalchemy import text

from app.cli.reset_test_db import alembic_config, reset_test_database
from app.core.db import make_engine
from tests.conftest import TEST_DATABASE_URL, bearer, make_settings
from tests.integration.helpers import url
from tests.integration.test_analytics import queue, work
from tests.integration.test_scheduling import allocated_event, generate, run_worker


def test_every_migration_can_be_undone_and_applied_again():
    reset_test_database(make_settings())
    config = alembic_config(TEST_DATABASE_URL)
    command.upgrade(config, "head")
    command.downgrade(config, "base")
    engine = make_engine(TEST_DATABASE_URL)
    try:
        with engine.connect() as connection:
            tables = connection.scalar(
                text("select count(*) from information_schema.tables where table_schema='public'")
            )
        assert tables == 1  # only alembic's own version table is left
        command.upgrade(config, "head")
        with engine.connect() as connection:
            assert connection.scalar(text("select count(*) from benchmark_runs")) == 0
    finally:
        engine.dispose()


def test_a_scheduling_job_left_running_by_a_crashed_worker_is_finished(api, db):
    event, _, _ = allocated_event(api)
    job = generate(api, event).json()["job_id"]
    with db.begin() as connection:
        connection.execute(
            text(
                "update scheduling_jobs set status='RUNNING', attempts=1, "
                "lease_until=now() - interval '1 minute'"
            )
        )
    run_worker(api)
    status = api.http.get(url(event, f"/schedule-jobs/{job}"), headers=bearer()).json()
    assert status["status"] == "DONE" and status["proposal_id"]


def test_a_benchmark_left_running_by_a_crashed_worker_is_finished(api, db):
    event = api.event()
    run = queue(api, event, seed=2).json()["run_id"]
    with db.begin() as connection:
        connection.execute(
            text(
                "update benchmark_runs set status='RUNNING', attempts=1, "
                "lease_until=now() - interval '1 minute'"
            )
        )
    work(api)
    done = api.http.get(url(event, f"/benchmark/{run}"), headers=bearer()).json()
    assert done["status"] == "DONE" and done["results"]["comparison"]
