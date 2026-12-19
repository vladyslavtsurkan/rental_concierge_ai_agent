import datetime as dt
from decimal import Decimal

import pytest
from pydantic import ValidationError

from concierge.services.ingestion.rejects import reject_reason
from concierge.services.ingestion.rows import CalendarRow, ListingRow, NeighbourhoodRow


def listing(**overrides) -> dict[str, str]:
    """A valid raw listing row (all strings, like csv.DictReader gives), plus an unused column."""
    row = {
        "id": "42",
        "name": "Cosy loft",
        "listing_url": "https://example.test/rooms/42",
        "property_type": "Entire loft",
        "room_type": "Entire home/apt",
        "accommodates": "2",
        "neighbourhood_cleansed": "Fremont",
        "latitude": "47.65",
        "longitude": "-122.35",
        "amenities": '["Wifi"]',
        "price": "$1,234.00",
        "host_name": "ignored column",
    }
    row.update(overrides)
    return row


def test_valid_listing_is_cleaned():
    row = ListingRow.model_validate(
        listing(
            bedrooms="2.0",
            has_availability="t",
            host_is_superhost="f",
            first_review="2026-01-31",
            review_scores_rating="4.85",
            maximum_nights="2147483647",
        )
    )
    assert row.price == Decimal("1234.00")
    assert row.bedrooms == 2
    assert row.has_availability is True
    assert row.host_is_superhost is False
    assert row.first_review == dt.date(2026, 1, 31)
    assert row.review_scores_rating == Decimal("4.85")
    assert row.maximum_nights == 2147483647
    assert row.amenities == ["Wifi"]
    assert row.neighbourhood == "Fremont"  # renamed from neighbourhood_cleansed
    assert "host_name" not in row.model_dump()


def test_empty_cells_become_none_and_price_is_never_zero():
    row = ListingRow.model_validate(
        listing(price="", bedrooms="", has_availability="", first_review="", amenities="")
    )
    assert row.price is None
    assert row.bedrooms is None
    assert row.has_availability is None
    assert row.first_review is None
    assert row.amenities == []


@pytest.mark.parametrize(
    ("field", "value"),
    [
        ("price", "€99.00"),
        ("price", "$-5.00"),
        ("accommodates", "0"),
        ("accommodates", "two"),
        ("bedrooms", "1.5"),
        ("latitude", "91"),
        ("longitude", "-181"),
        ("latitude", "nan"),
        ("review_scores_rating", "5.5"),
        ("amenities", "not json"),
        ("first_review", "31/01/2026"),
        ("name", ""),
        ("neighbourhood_cleansed", ""),
        ("minimum_nights", str(2**31)),
    ],
)
def test_invalid_listing_is_rejected(field, value):
    with pytest.raises(ValidationError):
        ListingRow.model_validate(listing(**{field: value}))


def test_reject_reason_never_contains_the_bad_value():
    secret = "Jane Doe 555-0100"
    with pytest.raises(ValidationError) as caught:
        ListingRow.model_validate(listing(accommodates=secret, latitude=secret))
    reason = reject_reason(caught.value)
    assert secret not in reason
    assert "accommodates:int_parsing" in reason
    assert "latitude:float_parsing" in reason


def test_calendar_row():
    row = CalendarRow.model_validate(
        {
            "listing_id": "7",
            "date": "2026-09-22",
            "available": "f",
            "minimum_nights": "30",
            "maximum_nights": "1125",
        }
    )
    assert (row.listing_id, row.date, row.available) == (7, dt.date(2026, 9, 22), False)
    with pytest.raises(ValidationError):
        CalendarRow.model_validate({"listing_id": "7", "date": "2026-13-45", "available": "t"})
    with pytest.raises(ValidationError):  # availability is required, an empty cell is not "false"
        CalendarRow.model_validate({"listing_id": "7", "date": "2026-09-22", "available": ""})


def test_neighbourhood_row_needs_both_fields():
    NeighbourhoodRow.model_validate({"neighbourhood": "Fremont", "neighbourhood_group": "Other"})
    with pytest.raises(ValidationError):
        NeighbourhoodRow.model_validate({"neighbourhood": "Fremont", "neighbourhood_group": ""})
