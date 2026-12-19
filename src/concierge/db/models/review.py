import datetime as dt

from sqlalchemy import BigInteger, ForeignKey, Index
from sqlalchemy.orm import Mapped, mapped_column

from .base import Base


class Review(Base):
    __tablename__ = "reviews"

    listing_id: Mapped[int] = mapped_column(BigInteger, primary_key=True, autoincrement=False)
    id: Mapped[int] = mapped_column(BigInteger, primary_key=True, autoincrement=False)
    date: Mapped[dt.date]
    comment_masked: Mapped[str] = mapped_column(
        comment="HTML cleaned and PII masked at ingest. "
        "The raw text, reviewer_name and reviewer_id are never stored."
    )
    language: Mapped[str | None]
    first_seen_snapshot: Mapped[dt.date] = mapped_column(ForeignKey("snapshots.snapshot_date"))

    __table_args__ = (
        Index("reviews_listing_date_idx", "listing_id", "date"),
        {
            "comment": "No FK to listings on purpose: reviews outlive listings that vanish from "
            "later snapshots. The id alone is not unique in the source "
            "(same review on several listings)."
        },
    )
