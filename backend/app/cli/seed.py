"""Add one synthetic event with a vendor and a volunteer for local testing."""

import argparse
import uuid
from datetime import timedelta

from sqlalchemy import select

from app.core.config import Settings
from app.core.db import make_engine, make_session_factory
from app.core.orm import now
from app.modules.auth.models import User
from app.modules.events.models import Event
from app.modules.participants.models import Vendor, Volunteer


def seed(sessions, user: str) -> dict[str, str]:
    start = now().replace(microsecond=0) + timedelta(days=1)
    with sessions.begin() as session:
        owner = session.scalar(select(User).where(User.cognito_sub == user))
        if owner is None:
            owner = User(id=uuid.uuid4(), cognito_sub=user)
            session.add(owner)
            session.flush()
        event = Event(
            id=uuid.uuid4(),
            owner_id=owner.id,
            name="Winter Fest (synthetic)",
            location="Demo venue",
            timezone="Asia/Kolkata",
            setup_start_at=start,
            load_in_end_at=start + timedelta(hours=3),
            opening_at=start + timedelta(hours=4),
            end_at=start + timedelta(hours=12),
            base_fee_paise=500000,
            arrival_buffer_min=5,
            stage="ONBOARDING",
            is_synthetic=True,
        )
        session.add(event)
        session.flush()
        vendor = Vendor(
            id=uuid.uuid4(),
            event_id=event.id,
            name="Demo Candles",
            category="CRAFT",
            status="CONFIRMED",
            required_width_m=3,
            required_length_m=3,
            requires_electricity=False,
            requires_water=False,
            vehicle_type="VAN",
            eta_at=start + timedelta(minutes=30),
            unload_min=15,
            setup_min=25,
            helpers_required=1,
        )
        volunteer = Volunteer(
            id=uuid.uuid4(),
            event_id=event.id,
            name="Demo Helper",
            shift_start_at=start,
            shift_end_at=start + timedelta(hours=12),
        )
        session.add_all([vendor, volunteer])
        return {
            "event_id": str(event.id),
            "vendor_id": str(vendor.id),
            "volunteer_id": str(volunteer.id),
        }


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--user", required=True, help="the same name used for dev_token")
    args = parser.parse_args()
    settings = Settings()
    if settings.is_production:
        raise SystemExit("Synthetic seeds are never loaded into production.")
    engine = make_engine(settings.database_url.get_secret_value())
    for key, value in seed(make_session_factory(engine), args.user).items():
        print(f"{key}={value}")
