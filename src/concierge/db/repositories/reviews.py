from typing import Any

from sqlalchemy import Select, select

from concierge.db.models import Review

from .base import BaseRepository


class ReviewRepository(BaseRepository[Review]):
    model = Review

    @staticmethod
    def texts_statement(language: str) -> Select[Any]:
        # comment_masked is the only text column a reader outside ingestion may select
        return (
            select(Review.listing_id, Review.id, Review.date, Review.comment_masked)
            .where(Review.language == language)
            .order_by(Review.listing_id, Review.id)
        )

    async def texts(self, language: str) -> list[dict[str, Any]]:
        """Masked review texts in one language, ordered by key."""
        result = await self.session.execute(self.texts_statement(language))
        return [dict(row) for row in result.mappings()]
