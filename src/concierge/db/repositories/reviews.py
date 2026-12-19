from concierge.db.models import Review

from .base import BaseRepository


class ReviewRepository(BaseRepository[Review]):
    model = Review
