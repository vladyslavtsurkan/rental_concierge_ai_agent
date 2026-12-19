from concierge.db.models import SavedSearch

from .base import BaseRepository


class SavedSearchRepository(BaseRepository[SavedSearch]):
    model = SavedSearch
