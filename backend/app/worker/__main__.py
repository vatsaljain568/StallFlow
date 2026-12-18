"""Worker entrypoint: runs queued scheduling jobs."""

import logging
import signal
import threading

from sqlalchemy.exc import SQLAlchemyError

from app.core.config import Settings
from app.core.db import is_reachable, make_engine, make_session_factory
from app.modules.analytics.jobs import run_once as run_benchmark
from app.modules.auction.jobs import run_once as run_auctions
from app.modules.scheduling.jobs import run_once as run_scheduling

logger = logging.getLogger("stallflow.worker")


def run_once(sessions, settings: Settings) -> bool:
    """One unit of work: scheduling jobs first, then due auctions, then benchmark runs."""
    return (
        run_scheduling(sessions, settings)
        or run_auctions(sessions, settings)
        or run_benchmark(sessions, settings)
    )


def run(settings: Settings, stop: threading.Event, once: bool = False) -> bool:
    engine = make_engine(settings.database_url.get_secret_value())
    sessions = make_session_factory(engine)
    healthy = None
    try:
        while not stop.is_set():
            reachable = is_reachable(engine)
            if reachable != healthy:
                logger.info("database %s", "reachable" if reachable else "unreachable")
                healthy = reachable
            worked = False
            if reachable:
                try:
                    worked = run_once(sessions, settings)
                except SQLAlchemyError as error:  # e.g. migrations not applied yet
                    logger.error("could not take a job: %s", type(error).__name__)
            if once:
                break
            if not worked:
                stop.wait(settings.worker_poll_seconds)
    finally:
        engine.dispose()
    return bool(healthy)


def main() -> None:
    settings = Settings()
    logging.basicConfig(level=settings.log_level.upper())
    stop = threading.Event()
    for signum in (signal.SIGINT, signal.SIGTERM):
        signal.signal(signum, lambda *_: stop.set())
    logger.info("worker started")
    run(settings, stop)


if __name__ == "__main__":
    main()
