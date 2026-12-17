"""Imports every domain's tables so metadata is complete for migrations and tests."""

from app.auth.models import Invitation, ParticipantSession, User
from app.common.orm import AuditEvent, Base
from app.events.models import Event
from app.participants.models import Vendor, Volunteer
from app.venue.models import LoadingBay, Stall, VenueLayout, Zone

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
