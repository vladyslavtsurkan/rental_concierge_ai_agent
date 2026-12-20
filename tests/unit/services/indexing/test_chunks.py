from datetime import date
from decimal import Decimal

import pytest

from concierge.services.indexing.chunks import CHUNK_TOKENS, Chunker, point_id


@pytest.fixture(scope="module")
def chunker() -> Chunker:
    return Chunker()


def listing(**changes) -> dict:
    row = {
        "id": 7,
        "snapshot_date": date(2026, 9, 20),
        "name": "Sunny loft",
        "description": "Quiet street, close to the park.",
        "property_type": "Entire loft",
        "room_type": "Entire home/apt",
        "accommodates": 2,
        "bedrooms": 1,
        "amenities": ["Wifi", "Hot tub", "wifi ", "GE refrigerator"],
        "price": Decimal("180.00"),
        "latitude": 47.66,
        "longitude": -122.38,
        "review_scores_rating": Decimal("4.90"),
        "neighbourhood": "Adams",
        "neighbourhood_group": "Ballard",
    }
    return row | changes


def review(text: str = "Great host, quiet place.", **changes) -> dict:
    return {"listing_id": 7, "id": 99, "date": date(2026, 5, 1), "comment_masked": text} | changes


def test_listing_has_a_description_and_an_amenities_chunk(chunker):
    kinds = [c.payload["chunk_kind"] for c in chunker.listing_chunks(listing())]
    assert kinds == ["description", "amenities"]


def test_header_has_stable_fields_only(chunker):
    cheap = chunker.listing_chunks(listing(price=Decimal("90"), review_scores_rating=None))
    dear = chunker.listing_chunks(listing(price=Decimal("400"), accommodates=6))
    assert [c.text for c in cheap] == [c.text for c in dear]
    assert cheap[0].text.startswith("Entire loft in Adams, Ballard\nSunny loft\n")
    assert "180" not in "".join(c.text for c in chunker.listing_chunks(listing()))


def test_missing_values_are_absent_from_the_payload(chunker):
    payload = chunker.listing_chunks(listing(price=None, bedrooms=None))[0].payload
    assert "price" not in payload and "bedrooms" not in payload
    assert payload["location"] == {"lat": 47.66, "lon": -122.38}


def test_amenities_are_unique_in_text_and_lowercase_in_payload(chunker):
    amenities = chunker.listing_chunks(listing())[1]
    assert amenities.text.endswith("Amenities: Wifi, Hot tub, wifi, GE refrigerator")
    assert amenities.payload["amenities"] == ["wifi", "hot tub", "ge refrigerator"]


def test_listing_without_description_has_only_the_amenities_chunk(chunker):
    chunks = chunker.listing_chunks(listing(description=None))
    assert [c.payload["chunk_kind"] for c in chunks] == ["amenities"]
    assert chunker.listing_chunks(listing(description=None, amenities=[])) == []


def test_review_carries_listing_filter_fields(chunker):
    [chunk] = chunker.review_chunks(review(), listing(), in_latest_snapshot=False)
    assert chunk.text == "Guest review. Entire home/apt in Adams, Ballard\nGreat host, quiet place."
    assert chunk.payload | {} == {
        "review_id": 99,
        "listing_id": 7,
        "date": "2026-05-01T00:00:00Z",
        "in_latest_snapshot": False,
        "snapshot_date": "2026-09-20",
        "neighbourhood": "Adams",
        "neighbourhood_group": "Ballard",
        "room_type": "Entire home/apt",
        "price": 180.0,
        "accommodates": 2,
        "location": {"lat": 47.66, "lon": -122.38},
    }


def test_long_text_is_split_and_every_part_has_the_header(chunker):
    long_text = " ".join(f"Sentence number {i} about the stay." for i in range(200))
    chunks = chunker.review_chunks(review(long_text), listing(), in_latest_snapshot=True)
    assert len(chunks) > 1
    header = "Guest review. Entire home/apt in Adams, Ballard\n"
    for chunk in chunks:
        assert chunk.text.startswith(header)
        assert chunker.count_tokens(chunk.text.removeprefix(header)) <= CHUNK_TOKENS
    assert len({c.point_id for c in chunks}) == len(chunks)
    again = chunker.review_chunks(review(long_text), listing(), in_latest_snapshot=True)
    assert [c.point_id for c in again] == [c.point_id for c in chunks]


def test_point_ids_are_stable_and_distinct_per_key():
    assert point_id("review:1:2:0") == point_id("review:1:2:0")
    assert point_id("review:1:2:0") != point_id("review:2:2:0")  # same review id, other listing


def test_content_hash_follows_the_text_only(chunker):
    a = chunker.listing_chunks(listing())[0]
    b = chunker.listing_chunks(listing(price=Decimal("1")))[0]
    c = chunker.listing_chunks(listing(name="Dark loft"))[0]
    assert a.content_hash == b.content_hash != c.content_hash


def test_coordinates_are_rounded_so_the_server_value_compares_equal(chunker):
    row = listing(latitude=47.63772964477539, longitude=-122.27680969238281)
    assert chunker.listing_chunks(row)[0].payload["location"] == {
        "lat": 47.63773,
        "lon": -122.27681,
    }
