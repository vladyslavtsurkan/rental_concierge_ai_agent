import pytest
from pydantic import ValidationError

from concierge.vectorstore import LISTINGS, REVIEWS, ListingPayload, ReviewPayload

BASE = {
    "text": "t",
    "content_hash": "h",
    "embedding_model": "m",
    "embedding_dim": 8,
    "chunker_version": 1,
    "snapshot_date": "2026-09-20",
    "listing_id": 7,
    "neighbourhood": "Adams",
    "neighbourhood_group": "Ballard",
    "room_type": "Entire home/apt",
    "accommodates": 2,
    "location": {"lat": 47.66, "lon": -122.38},
}
LISTING = BASE | {"chunk_kind": "amenities", "property_type": "Loft", "amenities": ["wifi"]}
REVIEW = BASE | {"review_id": 9, "date": "2026-05-01T00:00:00Z", "in_latest_snapshot": True}


def test_a_misspelled_field_is_refused():
    with pytest.raises(ValidationError):
        ListingPayload(**LISTING, prices=100.0)


def test_a_missing_value_is_left_out_not_null():
    dumped = ListingPayload(**LISTING, price=None).model_dump(mode="json", exclude_none=True)
    assert "price" not in dumped and "bedrooms" not in dumped
    assert dumped["location"] == {"lat": 47.66, "lon": -122.38}


def test_dates_are_written_in_the_form_the_server_returns():
    dumped = ReviewPayload(**REVIEW).model_dump(mode="json", exclude_none=True)
    assert dumped["date"] == "2026-05-01T00:00:00Z"
    assert dumped["snapshot_date"] == "2026-09-20"


@pytest.mark.parametrize("spec", [LISTINGS, REVIEWS], ids=lambda s: s.name)
def test_every_index_names_a_real_payload_field(spec):
    assert set(spec.indexes) <= set(spec.payload_model.model_fields)
