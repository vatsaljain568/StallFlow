import uuid
from datetime import datetime

from sqlalchemy.orm import Mapped, mapped_column

from app.core.orm import Base, created, event_key, primary_key


class Notification(Base):
    __tablename__ = "notifications"

    id: Mapped[uuid.UUID] = primary_key()
    event_id: Mapped[uuid.UUID] = event_key()
    subject_type: Mapped[str]
    subject_id: Mapped[uuid.UUID] = mapped_column(index=True)
    kind: Mapped[str]
    payload: Mapped[dict]
    schedule_version_id: Mapped[uuid.UUID | None]
    created_at: Mapped[datetime] = created()
    read_at: Mapped[datetime | None]
