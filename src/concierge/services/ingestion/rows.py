"""Validation of one source CSV row per table.

A bad row becomes a reject, never a crashed batch. The limits mirror the CHECK constraints and
column types in `concierge.db.models`, so the database is the last line of defence, not the first.
These models are internal to the ingestion package; nothing outside it sees them.
"""

import datetime as dt
from decimal import Decimal
from typing import Annotated, Any

from pydantic import BaseModel, BeforeValidator, ConfigDict, Field, model_validator

from .parsing import parse_amenities, parse_price

Int32 = Annotated[int, Field(ge=-(2**31), le=2**31 - 1)]
# Constraints go on the Decimal, not on `Decimal | None`: pydantic would apply `ge` to None too.
Price = Annotated[
    Annotated[Decimal, Field(ge=0, lt=Decimal(10**8), allow_inf_nan=False)]
    | None,  # numeric(10, 2)
    BeforeValidator(parse_price),
]
Score = Annotated[Decimal, Field(ge=0, le=5, allow_inf_nan=False)] | None  # numeric(3, 2)
Amenities = Annotated[list[Any], BeforeValidator(parse_amenities)]


class _SourceRow(BaseModel):
    # extra="ignore": the source files have more columns than we keep.
    model_config = ConfigDict(extra="ignore", str_strip_whitespace=True, populate_by_name=True)

    @model_validator(mode="before")
    @classmethod
    def _blank_is_missing(cls, data: Any) -> Any:
        """CSV has no NULL: an empty cell means missing."""
        return {k: (None if isinstance(v, str) and not v.strip() else v) for k, v in data.items()}


class NeighbourhoodRow(_SourceRow):
    neighbourhood: str = Field(min_length=1)
    neighbourhood_group: str = Field(min_length=1)


class ListingRow(_SourceRow):
    id: int
    name: str = Field(min_length=1)
    description: str | None = None
    listing_url: str = Field(min_length=1)
    property_type: str = Field(min_length=1)
    room_type: str = Field(min_length=1)
    accommodates: Int32 = Field(gt=0)
    bedrooms: Int32 | None = None
    beds: Int32 | None = None
    bathrooms_text: str | None = None
    amenities: Amenities = Field(default_factory=list)
    price: Price = None
    minimum_nights: Int32 | None = None
    maximum_nights: int | None = None  # bigint: the source uses 2147483647 for "no limit"
    has_availability: bool | None = None
    availability_30: Int32 | None = None
    availability_60: Int32 | None = None
    availability_90: Int32 | None = None
    availability_365: Int32 | None = None
    number_of_reviews: Int32 | None = None
    number_of_reviews_ltm: Int32 | None = None
    first_review: dt.date | None = None
    last_review: dt.date | None = None
    review_scores_rating: Score = None
    review_scores_accuracy: Score = None
    review_scores_cleanliness: Score = None
    review_scores_checkin: Score = None
    review_scores_communication: Score = None
    review_scores_location: Score = None
    review_scores_value: Score = None
    neighbourhood: str = Field(min_length=1, validation_alias="neighbourhood_cleansed")
    latitude: float = Field(ge=-90, le=90, allow_inf_nan=False)
    longitude: float = Field(ge=-180, le=180, allow_inf_nan=False)
    host_is_superhost: bool | None = None
    host_listings_count: Int32 | None = None


class ReviewRow(_SourceRow):
    """One line of reviews.csv.gz. `reviewer_id` is deliberately not declared: with
    extra="ignore" it is dropped at validation and can never reach a log or the database.
    `reviewer_name` is kept only until the comment is masked (see ReviewLoader.transform)."""

    listing_id: int
    id: int
    date: dt.date
    reviewer_name: str | None = None
    comments: str = Field(min_length=1)


class CalendarRow(_SourceRow):
    listing_id: int
    date: dt.date
    available: bool
    minimum_nights: Int32 | None = None
    maximum_nights: int | None = None
