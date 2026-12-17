"""Imports every domain's tables so metadata is complete for migrations and tests."""

from app.core.orm import AuditEvent, Base
from app.modules.auth.models import Invitation, ParticipantSession, User
from app.modules.events.models import Event
from app.modules.participants.models import Vendor, Volunteer
from app.modules.venue.models import LoadingBay, Stall, VenueLayout, Zone

__all__ = [
    "AuditEvent",
    "Base",
    "Event",
    "Invitation",
    "LoadingBay",
    "ParticipantSession",
    "Stall",
    "User",
    "Vendor",
    "VenueLayout",
    "Volunteer",
    "Zone",
]
