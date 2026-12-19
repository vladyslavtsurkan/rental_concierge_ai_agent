from concierge.db.models import Listing

from .base import BaseRepository


class ListingRepository(BaseRepository[Listing]):
    model = Listing
