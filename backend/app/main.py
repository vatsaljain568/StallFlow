import logging
import secrets
from contextlib import asynccontextmanager
from pathlib import Path

from fastapi import FastAPI
from fastapi.middleware.cors import CORSMiddleware
from fastapi.staticfiles import StaticFiles

from app.api import health
from app.core.config import Settings
from app.core.db import make_engine, make_session_factory
from app.core.errors import install_error_handling
from app.core.ratelimit import RateLimiter
from app.modules.allocation.router import router as allocation_router
from app.modules.analytics.router import router as analytics_router
from app.modules.assistance.router import router as assistance_router
from app.modules.auction.router import router as auction_router
from app.modules.auth.router import router as auth_router
from app.modules.auth.tokens import build_verifier
from app.modules.checkin.router import router as checkin_router
from app.modules.events.router import router as events_router
from app.modules.events.updates import router as updates_router
from app.modules.notifications.router import router as notifications_router
from app.modules.operations.router import router as operations_router
from app.modules.participants.router import router as participants_router
from app.modules.scheduling.router import router as scheduling_router
from app.modules.venue.router import router as venue_router
from app.modules.venue.templates import router as templates_router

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
    app.state.verifier = build_verifier(settings)
    # Production requires SESSION_SECRET; locally a per-process key is enough.
    secret = settings.session_secret
    app.state.session_key = (
        secret.get_secret_value() if secret else secrets.token_urlsafe(32)
    ).encode()
    app.state.exchange_limiter = RateLimiter(settings.exchange_limit_per_minute)
    install_error_handling(app)
    if settings.allowed_origins:
        app.add_middleware(
            CORSMiddleware,
            allow_origins=sorted(settings.allowed_origins),
            allow_credentials=True,
            allow_methods=["GET", "POST", "PUT", "PATCH", "DELETE"],
            allow_headers=["Authorization", "Content-Type", "X-CSRF-Token", "Idempotency-Key"],
        )
    for router in (
        health.router,
        auth_router,
        events_router,
        participants_router,
        venue_router,
        templates_router,
        allocation_router,
        auction_router,
        scheduling_router,
        updates_router,
        notifications_router,
        operations_router,
        checkin_router,
        assistance_router,
        analytics_router,
    ):
        app.include_router(router, prefix=API_PREFIX)
    if not settings.is_production and TEST_CLIENT.is_dir():
        app.mount("/test-client", StaticFiles(directory=TEST_CLIENT, html=True))
    return app
