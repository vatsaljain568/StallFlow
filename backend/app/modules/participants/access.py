"""Object scope: organisers see the whole event, participants only their own record."""

from sqlalchemy.orm import Session

from app.core.errors import ApiError
from app.modules.auth.principal import Principal
from app.modules.events.access import member_event, not_found
from app.modules.participants.models import Vendor, Volunteer


def scoped(session: Session, principal: Principal, event_id, model, role, subject_id, lock):
    event = member_event(session, principal, event_id, lock)
    if principal.actor_type not in ("ORGANISER", role):
        raise ApiError(403, "FORBIDDEN", "Not available to your role.")
    row = session.get(model, subject_id)
    own = principal.actor_type == "ORGANISER" or principal.actor_id == subject_id
    if row is None or row.event_id != event_id or not own:
        raise not_found()
    return event, row


def own_vendor(session, principal, event_id, vendor_id, lock=False):
    return scoped(session, principal, event_id, Vendor, "VENDOR", vendor_id, lock)


def own_volunteer(session, principal, event_id, volunteer_id, lock=False):
    return scoped(session, principal, event_id, Volunteer, "VOLUNTEER", volunteer_id, lock)
