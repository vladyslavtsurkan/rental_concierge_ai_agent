import datetime as dt

from sqlalchemy import BigInteger, ForeignKeyConstraint, Index
from sqlalchemy.orm import Mapped, mapped_column

from .base import Base


class Calendar(Base):
    __tablename__ = "calendar"

    snapshot_date: Mapped[dt.date] = mapped_column(primary_key=True)
    listing_id: Mapped[int] = mapped_column(BigInteger, primary_key=True, autoincrement=False)
    date: Mapped[dt.date] = mapped_column(primary_key=True)
    available: Mapped[bool]
    minimum_nights: Mapped[int | None]
    maximum_nights: Mapped[int | None] = mapped_column(BigInteger)

    __table_args__ = (
        ForeignKeyConstraint(
            ["snapshot_date", "listing_id"],
            ["listings.snapshot_date", "listings.id"],
            ondelete="CASCADE",
        ),
        Index("calendar_snapshot_date_idx", "snapshot_date", "date"),
        {
            "comment": "90 days from snapshot_date. The source has no price column: "
            "price lives in listings."
        },
    )
