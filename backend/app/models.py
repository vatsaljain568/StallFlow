"""Imports every domain's tables so metadata is complete for migrations and tests."""

from app.core.idempotency import IdempotencyRecord
from app.core.orm import AuditEvent, Base
from app.modules.allocation.models import AllocationCandidate, StallAllocation
from app.modules.analytics.models import BenchmarkRun
from app.modules.assistance.models import AssistanceNote, AssistanceRequest
from app.modules.auction.models import Auction, Bid, BidLeader
from app.modules.auth.models import Invitation, ParticipantSession, User
from app.modules.checkin.models import CheckInCode
from app.modules.events.models import Event
from app.modules.notifications.models import Notification
from app.modules.operations.models import (
    ActiveHelperAssignment,
    Disruption,
    UnloadingOperation,
    VendorReport,
)
from app.modules.participants.models import Unavailability, Vendor, Volunteer
from app.modules.scheduling.models import (
    ScheduleAssignment,
    ScheduleHelper,
    ScheduleVersion,
    SchedulingJob,
)
from app.modules.venue.models import LoadingBay, Stall, VenueLayout, VenueTemplate, Zone

__all__ = [
    "Auction",
    "CheckInCode",
    "Bid",
    "BidLeader",
    "BenchmarkRun",
    "AssistanceNote",
    "AssistanceRequest",
    "ActiveHelperAssignment",
    "Disruption",
    "UnloadingOperation",
    "VendorReport",
    "Notification",
    "ScheduleAssignment",
    "ScheduleHelper",
    "ScheduleVersion",
    "SchedulingJob",
    "AllocationCandidate",
    "IdempotencyRecord",
    "StallAllocation",
    "Unavailability",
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
    "VenueTemplate",
    "Volunteer",
    "Zone",
]
