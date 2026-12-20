from typing import Any

from sqlalchemy import Select, select
from sqlalchemy.dialects.postgresql import distinct_on

from concierge.db.models import Listing, Neighbourhood

from .base import BaseRepository

_INDEX_COLUMNS = (
    Listing.id,
    Listing.snapshot_date,
    Listing.name,
    Listing.description,
    Listing.property_type,
    Listing.room_type,
    Listing.accommodates,
    Listing.bedrooms,
    Listing.amenities,
    Listing.price,
    Listing.latitude,
    Listing.longitude,
    Listing.review_scores_rating,
    Listing.neighbourhood,
    Neighbourhood.neighbourhood_group,
)


class ListingRepository(BaseRepository[Listing]):
    model = Listing

    @staticmethod
    def newest_versions_statement() -> Select[Any]:
        return (
            select(*_INDEX_COLUMNS)
            .join(Neighbourhood, Neighbourhood.neighbourhood == Listing.neighbourhood)
            .ext(distinct_on(Listing.id))
            .order_by(Listing.id, Listing.snapshot_date.desc())
        )

    async def newest_versions(self) -> list[dict[str, Any]]:
        """Each listing once, from the newest snapshot that has it, with its neighbourhood group."""
        result = await self.session.execute(self.newest_versions_statement())
        return [dict(row) for row in result.mappings()]
