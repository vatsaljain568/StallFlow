"""What a particular vendor may see about stalls and zone helpers."""

import uuid

from sqlalchemy.orm import Session

from app.modules.allocation import service as allocation
from app.modules.allocation.matching import problems
from app.modules.auth.principal import Principal
from app.modules.participants.models import Vendor, Volunteer
from app.modules.venue.models import Zone


class VendorViewer:
    def __init__(self, session: Session, event, principal: Principal):
        self.vendor = None
        if principal.actor_type != "VENDOR":
            return
        self.vendor = session.get(Vendor, principal.actor_id)
        _, self.stalls = allocation.published(session, event.id)
        self.allocated = {a.stall_id for a in allocation.active_allocations(session, event.id)}

    def view(self, stall_id: str) -> dict:
        stall = next(s for ident, s in self.stalls.items() if str(ident) == stall_id)
        unavailable = stall.id in self.allocated or stall.stall_class == "RESERVED"
        reasons = None
        if allocation.complete(self.vendor):
            reasons = problems(allocation.needs(self.vendor), allocation.facts(stall))
        return {
            "availability": "UNAVAILABLE" if unavailable else "AVAILABLE",
            "compatible": None if reasons is None else not reasons,
            "incompatibility_reasons": reasons or [],
        }


def shared_helpers(session: Session, principal: Principal) -> dict:
    """Consented helper contacts, only for the zone of the vendor's own stall."""
    if principal.actor_type != "VENDOR":
        return {}
    mine = [
        a
        for a in allocation.active_allocations(session, principal.event_id)
        if a.vendor_id == principal.actor_id
    ]
    if not mine:
        return {}
    _, stalls = allocation.published(session, principal.event_id)
    zone = stalls[mine[0].stall_id].zone_id and session.get(Zone, stalls[mine[0].stall_id].zone_id)
    if not zone:
        return {}
    helpers = []
    idents = [zone.primary_volunteer_id, *map(uuid.UUID, zone.general_volunteer_ids)]
    for ident in dict.fromkeys(idents):
        volunteer = ident and session.get(Volunteer, ident)
        if volunteer and volunteer.share_contact:
            helpers.append({"name": volunteer.name, "contact_phone": volunteer.contact_phone})
    return {zone.id: helpers}
