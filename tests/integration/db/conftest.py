"""Fixtures for the repository tests."""

from datetime import date

import pytest

from concierge.db.uow import UnitOfWork

SNAPSHOT = date(2026, 9, 20)


@pytest.fixture
async def seeded(session_factory):
    """The parents a listing needs: snapshot 2026-09-20 and neighbourhood Fremont (committed)."""
    async with UnitOfWork(session_factory) as uow:
        await uow.snapshots.mark_started(
            SNAPSHOT, city="Seattle", source_base_url="u", license="CC BY 4.0"
        )
        await uow.neighbourhoods.create({"neighbourhood": "Fremont", "neighbourhood_group": "G"})


@pytest.fixture
def listing_values():
    """Factory: all columns of one listing row, as the repository takes them."""

    def make(listing_id: int) -> dict:
        return {
            "snapshot_date": date(2026, 9, 20),
            "id": listing_id,
            "name": f"Listing {listing_id}",
            "listing_url": "https://example.test",
            "property_type": "Entire home",
            "room_type": "Entire home/apt",
            "accommodates": 2,
            "amenities": [],
            "neighbourhood": "Fremont",
            "latitude": 47.6,
            "longitude": -122.3,
            "description": None, "bedrooms": None, "beds": None, "bathrooms_text": None,
            "price": None, "minimum_nights": None, "maximum_nights": None,
            "has_availability": None, "availability_30": None, "availability_60": None,
            "availability_90": None, "availability_365": None, "number_of_reviews": None,
            "number_of_reviews_ltm": None, "first_review": None, "last_review": None,
            "review_scores_rating": None, "review_scores_accuracy": None,
            "review_scores_cleanliness": None, "review_scores_checkin": None,
            "review_scores_communication": None, "review_scores_location": None,
            "review_scores_value": None, "host_is_superhost": None, "host_listings_count": None,
        }  # fmt: skip

    return make
