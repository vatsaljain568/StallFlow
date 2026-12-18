import uuid
from datetime import datetime

from sqlalchemy import ForeignKey
from sqlalchemy.orm import Mapped, mapped_column

from app.core.orm import Base, created, event_key, primary_key


class CheckInCode(Base):
    """A one-time code a vendor shows as a QR. Only its hash is stored."""

    __tablename__ = "check_in_codes"

    id: Mapped[uuid.UUID] = primary_key()
    event_id: Mapped[uuid.UUID] = event_key()
    vendor_id: Mapped[uuid.UUID] = mapped_column(
        ForeignKey("vendors.id", ondelete="CASCADE"), index=True
    )
    token_hash: Mapped[str] = mapped_column(unique=True)
    expires_at: Mapped[datetime]
    used_at: Mapped[datetime | None]
    revoked_at: Mapped[datetime | None]
    created_at: Mapped[datetime] = created()
