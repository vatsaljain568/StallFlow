import uuid
from datetime import datetime

from sqlalchemy import Index
from sqlalchemy.dialects.postgresql import JSONB
from sqlalchemy.orm import Mapped, mapped_column

from app.core.orm import Base, created, event_key, primary_key


class BenchmarkRun(Base):
    """One queued, simulated FCFS vs CP-SAT run. It only ever writes to this table."""

    __tablename__ = "benchmark_runs"
    __table_args__ = (Index("ix_benchmark_runs_status_created", "status", "created_at"),)

    id: Mapped[uuid.UUID] = primary_key()
    event_id: Mapped[uuid.UUID] = event_key()
    seed: Mapped[int]
    scenario: Mapped[str]
    status: Mapped[str] = mapped_column(default="QUEUED")
    inputs: Mapped[dict] = mapped_column(JSONB, default=dict)
    results: Mapped[dict | None] = mapped_column(JSONB)
    error_code: Mapped[str | None]
    attempts: Mapped[int] = mapped_column(default=0)
    lease_until: Mapped[datetime | None]
    created_at: Mapped[datetime] = created()
    completed_at: Mapped[datetime | None]
