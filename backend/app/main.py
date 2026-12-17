import logging
from contextlib import asynccontextmanager
from pathlib import Path

from fastapi import FastAPI
from fastapi.staticfiles import StaticFiles

from app import health
from app.common.errors import install_error_handling
from app.config import Settings
from app.db import make_engine, make_session_factory

API_PREFIX = "/api/v1"
TEST_CLIENT = Path(__file__).resolve().parents[2] / "test-client"


def create_app(settings: Settings | None = None) -> FastAPI:
    settings = settings or Settings()
    logging.basicConfig(level=settings.log_level.upper())
    engine = make_engine(settings.database_url.get_secret_value())

    @asynccontextmanager
    async def lifespan(_: FastAPI):
        yield
        engine.dispose()

    app = FastAPI(title="StallFlow API", version="0.1.0", lifespan=lifespan)
    app.state.settings = settings
    app.state.engine = engine
    app.state.sessions = make_session_factory(engine)
    install_error_handling(app)
    app.include_router(health.router, prefix=API_PREFIX)
    if not settings.is_production and TEST_CLIENT.is_dir():
        app.mount("/test-client", StaticFiles(directory=TEST_CLIENT, html=True))
    return app
