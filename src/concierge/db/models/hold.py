from datetime import date
from decimal import Decimal

from sqlalchemy import BigInteger, CheckConstraint, ForeignKeyConstraint, Numeric, func, text
from sqlalchemy.dialects.postgresql import ExcludeConstraint
from sqlalchemy.orm import Mapped, mapped_column

from .base import Base, TimestampMixin, UUIDv7PrimaryKeyMixin


class Hold(UUIDv7PrimaryKeyMixin, TimestampMixin, Base):
    __tablename__ = "holds"

    listing_id: Mapped[int] = mapped_column(BigInteger)
    snapshot_date: Mapped[date]
    check_in: Mapped[date]
    check_out: Mapped[date]
    guests: Mapped[int]
    price_at_hold: Mapped[Decimal | None] = mapped_column(Numeric(10, 2))
    status: Mapped[str] = mapped_column(server_default="active")
    thread_id: Mapped[str | None]

    __table_args__ = (
        CheckConstraint("guests > 0", name="guests_positive"),
        CheckConstraint("price_at_hold >= 0", name="price_non_negative"),
        CheckConstraint("status IN ('active', 'cancelled')", name="status_valid"),
        CheckConstraint("check_out > check_in", name="dates_ordered"),
        ForeignKeyConstraint(
            ["snapshot_date", "listing_id"], ["listings.snapshot_date", "listings.id"]
        ),
        # Two active holds on one listing may not overlap, even under concurrent writes.
        # btree_gist (created in the migration) lets one constraint mix = and && operators.
        ExcludeConstraint(
            ("listing_id", "="),
            (func.daterange(text("check_in"), text("check_out")), "&&"),
            where=text("status = 'active'"),
            using="gist",
            name="holds_no_overlap",
        ),
        {
            "comment": "Written only after a human approves the interrupt(). The exclusion "
            "constraint forbids two active holds on overlapping dates for the same listing."
        },
    )
