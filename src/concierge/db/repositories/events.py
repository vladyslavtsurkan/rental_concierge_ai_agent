from typing import Any

from sqlalchemy.dialects.postgresql import insert

from concierge.db.models import Event

from .base import BaseRepository


class EventRepository(BaseRepository[Event]):
    model = Event

    async def add_if_absent(self, *, idempotency_key: str, type: str, **values: Any) -> bool:
        """Insert once per idempotency key. Returns False when the event already existed.

        Replaying the same events twice must not create duplicates (Phase 6).
        """
        stmt = (
            insert(Event)
            .values(idempotency_key=idempotency_key, type=type, **values)
            .on_conflict_do_nothing(index_elements=["idempotency_key"])
            .returning(Event.id)
        )
        return (await self.session.execute(stmt)).first() is not None
