"""Reusable venue layouts. A template belongs to one organiser and holds geometry only."""

import uuid

from fastapi import APIRouter, Depends, Response
from pydantic import Field
from sqlalchemy import func, select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from app.core import schemas
from app.core.errors import ApiError
from app.core.orm import audit
from app.modules.auth.principal import DbSession, Principal, require_organiser
from app.modules.events.access import not_found, owned_event
from app.modules.venue import service
from app.modules.venue.models import VenueTemplate
from app.modules.venue.schemas import LayoutDocument

router = APIRouter(tags=["venue-templates"])
MAX_TEMPLATES = 50


class TemplateIn(schemas.Request):
    name: str = Field(min_length=1, max_length=100)
    source_event_id: uuid.UUID


class ApplyIn(schemas.Request):
    template_id: uuid.UUID
    expected_draft_revision: int = Field(ge=0)


def summary(row: VenueTemplate) -> dict:
    return {
        "id": row.id,
        "name": row.name,
        "width_m": row.width_m,
        "height_m": row.height_m,
        "element_count": len(row.geometry),
        "created_at": row.created_at,
    }


def mine(session: Session, principal: Principal, template_id) -> VenueTemplate:
    row = session.get(VenueTemplate, template_id)
    if row is None or row.owner_id != principal.actor_id:
        raise not_found()
    return row


@router.post("/venue-templates", status_code=201)
def create_template(
    body: TemplateIn,
    principal: Principal = Depends(require_organiser),
    session: Session = DbSession,
):
    event = owned_event(session, principal, body.source_event_id)
    layout = service.layout_row(session, event.id, "DRAFT") or service.layout_row(
        session, event.id, "PUBLISHED"
    )
    if layout is None:
        raise ApiError(409, "NO_LAYOUT", "That event has no venue layout to save.")
    owned = (
        select(func.count())
        .select_from(VenueTemplate)
        .where(VenueTemplate.owner_id == principal.actor_id)
    )
    if session.scalar(owned) >= MAX_TEMPLATES:
        raise ApiError(409, "TEMPLATE_LIMIT", f"You can keep at most {MAX_TEMPLATES} templates.")
    elements = [{**element, "zone_id": None} for element in layout.geometry]
    row = VenueTemplate(
        id=uuid.uuid4(),
        owner_id=principal.actor_id,
        name=body.name,
        width_m=layout.width_m,
        height_m=layout.height_m,
        grid_increment_m=layout.grid_increment_m,
        geometry=elements,
    )
    try:
        with session.begin_nested():
            session.add(row)
    except IntegrityError:
        raise ApiError(
            409, "DUPLICATE_NAME", "You already have a template with that name."
        ) from None
    audit(session, principal, event.id, "venue.template_saved", row.id)
    return summary(row)


@router.get("/venue-templates")
def list_templates(principal: Principal = Depends(require_organiser), session: Session = DbSession):
    rows = session.scalars(
        select(VenueTemplate)
        .where(VenueTemplate.owner_id == principal.actor_id)
        .order_by(VenueTemplate.name, VenueTemplate.id)
    )
    return {"items": [summary(row) for row in rows], "next_cursor": None}


@router.get("/venue-templates/{template_id}")
def read_template(
    template_id: uuid.UUID,
    principal: Principal = Depends(require_organiser),
    session: Session = DbSession,
):
    row = mine(session, principal, template_id)
    return {
        **summary(row),
        "grid_increment_m": row.grid_increment_m,
        "elements": row.geometry,
    }


@router.delete("/venue-templates/{template_id}", status_code=204)
def delete_template(
    template_id: uuid.UUID,
    principal: Principal = Depends(require_organiser),
    session: Session = DbSession,
):
    session.delete(mine(session, principal, template_id))
    return Response(status_code=204)


@router.post("/events/{event_id}/venue/apply-template")
def apply_template(
    event_id: uuid.UUID,
    body: ApplyIn,
    principal: Principal = Depends(require_organiser),
    session: Session = DbSession,
):
    """Replace the draft with a copy of the template. Every element gets a new id."""
    event = owned_event(session, principal, event_id, lock=True)
    template = mine(session, principal, body.template_id)
    layout = LayoutDocument.model_validate(
        {
            "width_m": template.width_m,
            "height_m": template.height_m,
            "grid_increment_m": template.grid_increment_m,
            "elements": [
                {**element, "id": str(uuid.uuid4()), "zone_id": None}
                for element in template.geometry
            ],
        }
    )
    draft = service.save_draft(session, event, layout, body.expected_draft_revision)
    audit(session, principal, event.id, "venue.template_applied", template.id)
    return {
        "draft_revision": draft.draft_revision,
        "valid": not draft.validation_issues,
        "issues": draft.validation_issues,
        "layout": service.document(draft),
    }
