from fastapi import APIRouter, Request

from app.common.errors import ApiError
from app.db import is_reachable

router = APIRouter(prefix="/health", tags=["health"])


@router.get("/live")
def live() -> dict[str, str]:
    return {"status": "ok"}


@router.get("/ready")
def ready(request: Request) -> dict[str, str]:
    if not is_reachable(request.app.state.engine):
        raise ApiError(503, "DEPENDENCY_UNAVAILABLE", "Database is not reachable.")
    return {"status": "ready"}
