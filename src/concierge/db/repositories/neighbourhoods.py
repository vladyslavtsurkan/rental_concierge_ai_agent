from sqlalchemy import select

from concierge.db.models import Neighbourhood

from .base import BaseRepository


class NeighbourhoodRepository(BaseRepository[Neighbourhood]):
    model = Neighbourhood

    async def names(self) -> set[str]:
        return set(await self.session.scalars(select(Neighbourhood.neighbourhood)))
