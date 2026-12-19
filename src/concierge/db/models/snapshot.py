from datetime import date, datetime

from sqlalchemy import Text, func
from sqlalchemy.orm import Mapped, mapped_column

from .base import Base


class Snapshot(Base):
    __tablename__ = "snapshots"

    snapshot_date: Mapped[date] = mapped_column(
        primary_key=True,
        comment="Label from the source folder name. Not last_scraped, which is 1-2 days later.",
    )
    city: Mapped[str] = mapped_column(Text)
    source_base_url: Mapped[str] = mapped_column(Text)
    license: Mapped[str] = mapped_column(Text)
    started_at: Mapped[datetime] = mapped_column(server_default=func.now())
    completed_at: Mapped[datetime | None] = mapped_column(
        comment="NULL means the load did not finish (the row is inserted first, completed last)."
    )
