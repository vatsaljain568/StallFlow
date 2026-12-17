"""Who is calling. Identity, role and event always come from the credential, never the request."""

import hmac
import uuid
from dataclasses import dataclass

import jwt
from fastapi import Depends, Request
from sqlalchemy import select
from sqlalchemy.dialects.postgresql import insert
from sqlalchemy.orm import Session

from app.core.errors import ApiError
from app.core.orm import now
from app.modules.auth.models import ParticipantSession, User
from app.modules.auth.tokens import csrf_token, digest


@dataclass(frozen=True)
class Principal:
    actor_type: str  # ORGANISER, VENDOR or VOLUNTEER
    actor_id: uuid.UUID
    event_id: uuid.UUID | None = None
    session_id: uuid.UUID | None = None


def get_session(request: Request):
    """One database transaction per request: commit on success, roll back on any error."""
    with request.app.state.sessions.begin() as session:
        yield session


DbSession = Depends(get_session, scope="function")


def unauthenticated(message: str = "Sign in to continue.") -> ApiError:
    return ApiError(401, "UNAUTHENTICATED", message)


def check_origin(request: Request) -> None:
    settings = request.app.state.settings
    origin = request.headers.get("origin", "").rstrip("/")
    same_origin = not settings.is_production and origin == str(request.base_url).rstrip("/")
    if origin not in settings.allowed_origins and not same_origin:
        raise ApiError(403, "FORBIDDEN", "Request origin is not allowed.")


def organiser(request: Request, session: Session, token: str) -> Principal:
    verifier = request.app.state.verifier
    if verifier is None:
        raise unauthenticated("Organiser sign-in is not configured.")
    try:
        subject = verifier.subject(token)
    except jwt.PyJWKClientConnectionError as error:
        raise ApiError(503, "DEPENDENCY_UNAVAILABLE", "Identity service unreachable.") from error
    except jwt.PyJWTError as error:
        raise unauthenticated("Access token is invalid or expired.") from error
    session.execute(
        insert(User).values(id=uuid.uuid4(), cognito_sub=subject).on_conflict_do_nothing()
    )
    user_id = session.scalar(select(User.id).where(User.cognito_sub == subject))
    return Principal("ORGANISER", user_id)


def participant(request: Request, session: Session, secret: str) -> Principal:
    row = session.scalar(
        select(ParticipantSession).where(ParticipantSession.session_hash == digest(secret))
    )
    if row is None or row.revoked_at or row.expires_at <= now():
        raise ApiError(401, "SESSION_EXPIRED", "Your session has ended. Ask for a new link.")
    if request.method not in ("GET", "HEAD", "OPTIONS"):
        check_origin(request)
        expected = csrf_token(request.app.state.session_key, row.id)
        if not hmac.compare_digest(request.headers.get("x-csrf-token", ""), expected):
            raise ApiError(403, "FORBIDDEN", "Missing or wrong CSRF token.")
    return Principal(row.subject_type, row.subject_id, row.event_id, row.id)


def current_principal(request: Request, session: Session = DbSession) -> Principal:
    header = request.headers.get("authorization", "")
    if header.lower().startswith("bearer "):
        return organiser(request, session, header[7:].strip())
    secret = request.cookies.get(request.app.state.settings.session_cookie_name)
    if secret:
        return participant(request, session, secret)
    raise unauthenticated()


def require_organiser(principal: Principal = Depends(current_principal)) -> Principal:
    if principal.actor_type != "ORGANISER":
        raise ApiError(403, "FORBIDDEN", "Only an organiser can do this.")
    return principal


def require_participant(principal: Principal = Depends(current_principal)) -> Principal:
    if principal.actor_type == "ORGANISER":
        raise ApiError(403, "FORBIDDEN", "This is for vendor and volunteer sessions.")
    return principal
