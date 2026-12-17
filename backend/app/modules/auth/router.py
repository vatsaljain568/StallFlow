import uuid
from datetime import datetime, timedelta
from typing import Literal

from fastapi import APIRouter, Depends, Request, Response
from pydantic import AwareDatetime, BaseModel, Field
from sqlalchemy import select, update
from sqlalchemy.orm import Session

from app.core import schemas
from app.core.errors import ApiError
from app.core.orm import audit, now
from app.modules.auth.models import Invitation, ParticipantSession, User
from app.modules.auth.principal import (
    DbSession,
    Principal,
    check_origin,
    current_principal,
    require_organiser,
    require_participant,
)
from app.modules.auth.tokens import csrf_token, digest, new_secret
from app.modules.events.access import not_found, owned_event, require_stage
from app.modules.participants.models import Vendor, Volunteer

router = APIRouter(tags=["identity"])

SUBJECTS = {"VENDOR": Vendor, "VOLUNTEER": Volunteer}
INVITABLE_STAGES = ("ONBOARDING", "ALLOCATION_FINALIZED", "SETUP_ACTIVE", "OPEN")


class MeOut(BaseModel):
    actor_type: str
    actor_id: uuid.UUID
    event_id: uuid.UUID | None
    name: str | None


class NameIn(schemas.Request):
    display_name: str = Field(min_length=1, max_length=120)


class InvitationIn(schemas.Request):
    subject_type: Literal["VENDOR", "VOLUNTEER"]
    subject_id: uuid.UUID
    expires_at: AwareDatetime | None = None


class RevokeIn(schemas.Request):
    revoke_sessions: bool = True


class ExchangeIn(schemas.Request):
    token: str = Field(min_length=1, max_length=200)


class InvitationOut(schemas.Response):
    id: uuid.UUID
    subject_type: str
    subject_id: uuid.UUID
    expires_at: datetime
    redeemed_at: datetime | None
    revoked_at: datetime | None
    created_at: datetime


def describe(session: Session, principal: Principal) -> MeOut:
    if principal.actor_type == "ORGANISER":
        name = session.get(User, principal.actor_id).display_name
    else:
        name = session.get(SUBJECTS[principal.actor_type], principal.actor_id).name
    return MeOut(
        actor_type=principal.actor_type,
        actor_id=principal.actor_id,
        event_id=principal.event_id,
        name=name,
    )


@router.get("/me")
def me(principal: Principal = Depends(current_principal), session: Session = DbSession) -> MeOut:
    return describe(session, principal)


@router.patch("/me")
def rename(
    body: NameIn,
    principal: Principal = Depends(require_organiser),
    session: Session = DbSession,
) -> MeOut:
    session.get(User, principal.actor_id).display_name = body.display_name
    return describe(session, principal)


def revoke(session: Session, model, event_id, subject_type, subject_id) -> None:
    session.execute(
        update(model)
        .where(
            model.event_id == event_id,
            model.subject_type == subject_type,
            model.subject_id == subject_id,
            model.revoked_at.is_(None),
        )
        .values(revoked_at=now())
    )


@router.post("/events/{event_id}/invitations", status_code=201)
def create_invitation(
    event_id: uuid.UUID,
    body: InvitationIn,
    request: Request,
    principal: Principal = Depends(require_organiser),
    session: Session = DbSession,
):
    event = owned_event(session, principal, event_id, lock=True)
    require_stage(event, *INVITABLE_STAGES)
    subject = session.get(SUBJECTS[body.subject_type], body.subject_id)
    if subject is None or subject.event_id != event.id:
        raise not_found()
    ttl = timedelta(minutes=request.app.state.settings.invite_ttl_min)
    expires_at = body.expires_at or now() + ttl
    if expires_at <= now():
        raise ApiError(422, "VALIDATION_ERROR", "expires_at must be in the future.")
    # Reissuing replaces earlier links and ends sessions created from them.
    for model in (Invitation, ParticipantSession):
        revoke(session, model, event.id, body.subject_type, body.subject_id)
    token = new_secret()
    invitation = Invitation(
        id=uuid.uuid4(),
        event_id=event.id,
        subject_type=body.subject_type,
        subject_id=body.subject_id,
        token_hash=digest(token),
        expires_at=expires_at,
    )
    session.add(invitation)
    audit(session, principal, event.id, "invitation.created", invitation.id)
    return {"id": invitation.id, "expires_at": expires_at, "token": token}


@router.get("/events/{event_id}/invitations")
def list_invitations(
    event_id: uuid.UUID,
    principal: Principal = Depends(require_organiser),
    session: Session = DbSession,
):
    owned_event(session, principal, event_id)
    rows = session.scalars(
        select(Invitation)
        .where(Invitation.event_id == event_id)
        .order_by(Invitation.created_at.desc())
    )
    return {"items": [InvitationOut.model_validate(row) for row in rows], "next_cursor": None}


@router.post("/events/{event_id}/invitations/{invitation_id}/revoke")
def revoke_invitation(
    event_id: uuid.UUID,
    invitation_id: uuid.UUID,
    body: RevokeIn,
    principal: Principal = Depends(require_organiser),
    session: Session = DbSession,
) -> InvitationOut:
    owned_event(session, principal, event_id, lock=True)
    invitation = session.get(Invitation, invitation_id)
    if invitation is None or invitation.event_id != event_id:
        raise not_found()
    invitation.revoked_at = invitation.revoked_at or now()
    if body.revoke_sessions:
        revoke(
            session,
            ParticipantSession,
            event_id,
            invitation.subject_type,
            invitation.subject_id,
        )
    audit(session, principal, event_id, "invitation.revoked", invitation.id)
    return InvitationOut.model_validate(invitation)


def refusal(invitation: Invitation | None) -> ApiError:
    if invitation is None:
        code, message = "INVITATION_INVALID", "This link is not valid."
    elif invitation.revoked_at:
        code, message = "INVITATION_REVOKED", "This link was withdrawn."
    elif invitation.redeemed_at:
        code, message = "INVITATION_USED", "This link was already used."
    else:
        code, message = "INVITATION_EXPIRED", "This link has expired."
    return ApiError(401, code, message)


def session_view(request: Request, row: ParticipantSession) -> dict:
    return {
        "actor_type": row.subject_type,
        "actor_id": row.subject_id,
        "event_id": row.event_id,
        "expires_at": row.expires_at,
        "csrf_token": csrf_token(request.app.state.session_key, row.id),
    }


@router.post("/auth/invitations/exchange")
def exchange(body: ExchangeIn, request: Request, response: Response, session: Session = DbSession):
    check_origin(request)
    request.app.state.exchange_limiter.check(request.client.host if request.client else "unknown")
    settings = request.app.state.settings
    token_hash = digest(body.token)
    # One conditional update, so concurrent redemptions cannot both succeed.
    claimed = session.scalar(
        update(Invitation)
        .where(
            Invitation.token_hash == token_hash,
            Invitation.redeemed_at.is_(None),
            Invitation.revoked_at.is_(None),
            Invitation.expires_at > now(),
        )
        .values(redeemed_at=now())
        .returning(Invitation)
    )
    if claimed is None:
        raise refusal(session.scalar(select(Invitation).where(Invitation.token_hash == token_hash)))
    secret = new_secret()
    row = ParticipantSession(
        id=uuid.uuid4(),
        event_id=claimed.event_id,
        subject_type=claimed.subject_type,
        subject_id=claimed.subject_id,
        session_hash=digest(secret),
        expires_at=now() + timedelta(minutes=settings.session_ttl_min),
    )
    session.add(row)
    response.set_cookie(
        settings.session_cookie_name,
        secret,
        max_age=settings.session_ttl_min * 60,
        httponly=True,
        secure=settings.is_production or settings.cookie_samesite == "none",
        samesite=settings.cookie_samesite,
    )
    return session_view(request, row)


@router.get("/auth/session")
def current_session(
    request: Request,
    principal: Principal = Depends(require_participant),
    session: Session = DbSession,
):
    return session_view(request, session.get(ParticipantSession, principal.session_id))


@router.post("/auth/logout", status_code=204)
def logout(
    request: Request,
    response: Response,
    principal: Principal = Depends(require_participant),
    session: Session = DbSession,
):
    session.get(ParticipantSession, principal.session_id).revoked_at = now()
    response.delete_cookie(request.app.state.settings.session_cookie_name)
