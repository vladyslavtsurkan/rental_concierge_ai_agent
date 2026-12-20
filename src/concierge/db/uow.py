"""Unit of Work: one database transaction, opened and closed in one place.

    async with UnitOfWork() as uow:
        await uow.listings.upsert_many(rows)
                                    # leaving the block normally commits; an exception rolls back

All repositories of one `uow` share one session, so their writes commit or roll back together.
To abort without an exception call `await uow.rollback()`; leaving the block then writes nothing.
`commit()` is only needed to save a part of the work in the middle of a block.
Exceptions must leave the block to cause a rollback: a `try/except` inside the block that
swallows the error lets the block end normally, and that commits whatever was written so far.
Callers never touch engines or connections.

Where the session factory comes from: `Database()` (see `concierge.bootstrap`) puts it into a
context variable for the duration of its block, and `UnitOfWork()` reads it. You can also pass a
factory explicitly: `UnitOfWork(session_factory)`.

"A new Unit of Work" does NOT mean "a new database connection". A session is a cheap Python
object; it borrows a connection from the engine's pool and gives it back on close. What is new
each time is the transaction, on purpose: each unit commits or rolls back on its own.
Not re-entrant: use one `UnitOfWork` per transaction.
"""

from contextvars import ContextVar, Token
from types import TracebackType
from typing import Self

from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker

from .repositories import (
    CalendarRepository,
    EmbeddingCacheRepository,
    EventRepository,
    HoldRepository,
    ListingRepository,
    NeighbourhoodRepository,
    ReviewRepository,
    SavedSearchRepository,
    SnapshotRepository,
)

_current_factory: ContextVar[async_sessionmaker[AsyncSession] | None] = ContextVar(
    "session_factory", default=None
)


def bind_session_factory(factory: async_sessionmaker[AsyncSession]) -> Token:
    """Make `UnitOfWork()` use this factory until `unbind_session_factory(token)`."""
    return _current_factory.set(factory)


def unbind_session_factory(token: Token) -> None:
    _current_factory.reset(token)


class UnitOfWork:
    snapshots: SnapshotRepository
    neighbourhoods: NeighbourhoodRepository
    listings: ListingRepository
    calendar: CalendarRepository
    reviews: ReviewRepository
    holds: HoldRepository
    saved_searches: SavedSearchRepository
    events: EventRepository
    embedding_cache: EmbeddingCacheRepository

    def __init__(self, session_factory: async_sessionmaker[AsyncSession] | None = None) -> None:
        self._explicit_factory = session_factory
        self._session: AsyncSession | None = None

    async def __aenter__(self) -> Self:
        if self._session is not None:
            raise RuntimeError("UnitOfWork is already open; create one per transaction")
        factory = self._explicit_factory or _current_factory.get()
        if factory is None:
            raise RuntimeError("No database is open: wrap the code in `async with Database():`")
        session = factory()
        self._session = session
        self.snapshots = SnapshotRepository(session)
        self.neighbourhoods = NeighbourhoodRepository(session)
        self.listings = ListingRepository(session)
        self.calendar = CalendarRepository(session)
        self.reviews = ReviewRepository(session)
        self.holds = HoldRepository(session)
        self.saved_searches = SavedSearchRepository(session)
        self.events = EventRepository(session)
        self.embedding_cache = EmbeddingCacheRepository(session)
        return self

    async def __aexit__(
        self,
        exc_type: type[BaseException] | None,
        exc: BaseException | None,
        tb: TracebackType | None,
    ) -> None:
        session, self._session = self._session, None
        if session is None:
            return
        try:
            if exc_type is None:
                await session.commit()  # may raise (constraint, connection): then nothing is saved
            else:
                await session.rollback()  # also for CancelledError and KeyboardInterrupt
        finally:
            await session.close()  # closing rolls back anything still open

    @property
    def session(self) -> AsyncSession:
        if self._session is None:
            raise RuntimeError("UnitOfWork must be used inside 'async with'")
        return self._session

    async def commit(self) -> None:
        await self.session.commit()

    async def rollback(self) -> None:
        await self.session.rollback()
