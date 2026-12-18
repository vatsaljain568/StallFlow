import uuid
from datetime import datetime

from sqlalchemy import BigInteger, ForeignKey, Index, UniqueConstraint, text
from sqlalchemy.orm import Mapped, mapped_column

from app.core.orm import Base, created, event_key, primary_key, updated


class Auction(Base):
    """One bidding round for the premium stalls. DRAFT, OPEN, CLOSED or CANCELLED."""

    __tablename__ = "auctions"
    __table_args__ = (
        Index(
            "uq_auctions_one_live",
            "event_id",
            unique=True,
            postgresql_where=text("status <> 'CANCELLED'"),
        ),
    )

    id: Mapped[uuid.UUID] = primary_key()
    event_id: Mapped[uuid.UUID] = event_key()
    status: Mapped[str] = mapped_column(default="DRAFT")
    open_at: Mapped[datetime]
    close_at: Mapped[datetime]
    confirmation_deadline: Mapped[datetime]
    min_increment_paise: Mapped[int] = mapped_column(BigInteger)
    closed_at: Mapped[datetime | None]
    cancel_reason: Mapped[str | None]
    created_at: Mapped[datetime] = created()
    updated_at: Mapped[datetime] = updated()


class Bid(Base):
    """Every accepted bid, kept for the record even after it stops leading."""

    __tablename__ = "bids"

    id: Mapped[uuid.UUID] = primary_key()
    event_id: Mapped[uuid.UUID] = event_key()
    auction_id: Mapped[uuid.UUID] = mapped_column(
        ForeignKey("auctions.id", ondelete="CASCADE"), index=True
    )
    stall_id: Mapped[uuid.UUID]
    vendor_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("vendors.id", ondelete="CASCADE"))
    amount_paise: Mapped[int] = mapped_column(BigInteger)
    created_at: Mapped[datetime] = created()


class BidLeader(Base):
    """The one leading bid per stall, and at most one lead per vendor."""

    __tablename__ = "bid_leaders"
    __table_args__ = (UniqueConstraint("auction_id", "vendor_id", name="uq_bid_leaders_vendor"),)

    auction_id: Mapped[uuid.UUID] = mapped_column(
        ForeignKey("auctions.id", ondelete="CASCADE"), primary_key=True
    )
    stall_id: Mapped[uuid.UUID] = mapped_column(primary_key=True)
    bid_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("bids.id", ondelete="CASCADE"))
    vendor_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("vendors.id", ondelete="CASCADE"))
    amount_paise: Mapped[int] = mapped_column(BigInteger)
