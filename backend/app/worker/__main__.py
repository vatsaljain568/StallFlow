"""Worker entrypoint. Job claiming and solving arrive in Task 5; for now it checks the database."""

import logging
import signal
import threading

from app.core.config import Settings
from app.core.db import is_reachable, make_engine

logger = logging.getLogger("stallflow.worker")


def run(settings: Settings, stop: threading.Event, once: bool = False) -> bool:
    engine = make_engine(settings.database_url.get_secret_value())
    healthy = None
    try:
        while not stop.is_set():
            reachable = is_reachable(engine)
            if reachable != healthy:
                logger.info("database %s", "reachable" if reachable else "unreachable")
                healthy = reachable
            if once:
                break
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
    logger.info("worker started; no job types are implemented yet")
    run(settings, stop)


if __name__ == "__main__":
    main()
