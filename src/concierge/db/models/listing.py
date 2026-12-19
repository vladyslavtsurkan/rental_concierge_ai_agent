from datetime import date
from decimal import Decimal
from typing import Any

from sqlalchemy import BigInteger, CheckConstraint, ForeignKey, Index, Numeric, text
from sqlalchemy.dialects.postgresql import JSONB
from sqlalchemy.orm import Mapped, mapped_column

from .base import Base

SCORE = Numeric(3, 2)
_SCORE_COLUMNS = (
    "review_scores_rating",
    "review_scores_accuracy",
    "review_scores_cleanliness",
    "review_scores_checkin",
    "review_scores_communication",
    "review_scores_location",
    "review_scores_value",
)


class Listing(Base):
    __tablename__ = "listings"

    snapshot_date: Mapped[date] = mapped_column(
        ForeignKey("snapshots.snapshot_date"), primary_key=True
    )
    id: Mapped[int] = mapped_column(BigInteger, primary_key=True, autoincrement=False)
    name: Mapped[str]
    description: Mapped[str | None]
    listing_url: Mapped[str]
    property_type: Mapped[str]
    room_type: Mapped[str]
    accommodates: Mapped[int]
    bedrooms: Mapped[int | None]
    beds: Mapped[int | None]
    bathrooms_text: Mapped[str | None]
    amenities: Mapped[list[Any]] = mapped_column(JSONB, server_default=text("'[]'::jsonb"))
    price: Mapped[Decimal | None] = mapped_column(
        Numeric(10, 2),
        comment="USD per night. NULL when the source is empty (about 15%). "
        "Never 0 as a placeholder.",
    )
    minimum_nights: Mapped[int | None]
    maximum_nights: Mapped[int | None] = mapped_column(
        BigInteger, comment='bigint: the source uses 2147483647 (int4 max) as "no limit".'
    )
    has_availability: Mapped[bool | None]
    availability_30: Mapped[int | None]
    availability_60: Mapped[int | None]
    availability_90: Mapped[int | None]
    availability_365: Mapped[int | None]
    number_of_reviews: Mapped[int | None]
    number_of_reviews_ltm: Mapped[int | None]
    first_review: Mapped[date | None]
    last_review: Mapped[date | None]
    review_scores_rating: Mapped[Decimal | None] = mapped_column(SCORE)
    review_scores_accuracy: Mapped[Decimal | None] = mapped_column(SCORE)
    review_scores_cleanliness: Mapped[Decimal | None] = mapped_column(SCORE)
    review_scores_checkin: Mapped[Decimal | None] = mapped_column(SCORE)
    review_scores_communication: Mapped[Decimal | None] = mapped_column(SCORE)
    review_scores_location: Mapped[Decimal | None] = mapped_column(SCORE)
    review_scores_value: Mapped[Decimal | None] = mapped_column(SCORE)
    neighbourhood: Mapped[str] = mapped_column(ForeignKey("neighbourhoods.neighbourhood"))
    latitude: Mapped[float]
    longitude: Mapped[float]
    host_is_superhost: Mapped[bool | None]
    host_listings_count: Mapped[int | None]

    __table_args__ = (
        CheckConstraint("accommodates > 0", name="accommodates_positive"),
        CheckConstraint("price >= 0", name="price_non_negative"),
        CheckConstraint("latitude BETWEEN -90 AND 90", name="latitude_range"),
        CheckConstraint("longitude BETWEEN -180 AND 180", name="longitude_range"),
        *(CheckConstraint(f"{col} BETWEEN 0 AND 5", name=f"{col}_range") for col in _SCORE_COLUMNS),
        Index("listings_snapshot_neighbourhood_idx", "snapshot_date", "neighbourhood"),
        Index("listings_snapshot_price_idx", "snapshot_date", "price"),
    )
