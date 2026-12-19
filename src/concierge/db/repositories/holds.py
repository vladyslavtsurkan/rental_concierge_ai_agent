from concierge.db.models import Hold

from .base import BaseRepository


class HoldRepository(BaseRepository[Hold]):
    model = Hold
