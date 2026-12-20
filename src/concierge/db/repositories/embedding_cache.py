import itertools
from collections.abc import Collection

from sqlalchemy import select

from concierge.db.models import EmbeddingCacheEntry

from .base import BaseRepository

# one bound parameter per key; Postgres allows 65,535 per statement
_KEYS_PER_QUERY = 10_000


class EmbeddingCacheRepository(BaseRepository[EmbeddingCacheEntry]):
    model = EmbeddingCacheEntry

    async def vectors(self, keys: Collection[str]) -> dict[str, bytes]:
        """Stored vectors for the keys that are cached; missing keys are left out."""
        found: dict[str, bytes] = {}
        for batch in itertools.batched(keys, _KEYS_PER_QUERY):
            stmt = select(EmbeddingCacheEntry.key, EmbeddingCacheEntry.vector).where(
                EmbeddingCacheEntry.key.in_(batch)
            )
            found.update({key: vector for key, vector in await self.session.execute(stmt)})
        return found

    async def existing_keys(self, keys: Collection[str]) -> set[str]:
        found: set[str] = set()
        for batch in itertools.batched(keys, _KEYS_PER_QUERY):
            stmt = select(EmbeddingCacheEntry.key).where(EmbeddingCacheEntry.key.in_(batch))
            found.update(await self.session.scalars(stmt))
        return found
