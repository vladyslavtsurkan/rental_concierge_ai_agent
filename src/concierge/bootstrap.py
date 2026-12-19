"""Composition root: the one place that creates and disposes the database engine.

    async with Database():
        ...                      # any code in here can use `async with UnitOfWork() as uow:`

On enter it builds the async engine, checks that Postgres answers, and binds the session factory
for `UnitOfWork()`. On exit it unbinds the factory and closes the connection pool. A missing
POSTGRES_* setting raises `ConfigError`; an unreachable server raises `DatabaseUnavailableError`.
"""

from types import TracebackType
from typing import Self

from sqlalchemy.ext.asyncio import AsyncEngine

from concierge.db.engine import check_connection, make_async_engine, make_session_factory
from concierge.db.uow import bind_session_factory, unbind_session_factory


class Database:
    """Async context manager that owns the engine for the duration of its block."""

    def __init__(self) -> None:
        self._engine: AsyncEngine | None = None
        self._token = None

    async def __aenter__(self) -> Self:
        if self._engine is not None:
            raise RuntimeError("Database is already open; create one per block")
        engine = make_async_engine()
        try:
            await check_connection(engine)
        except BaseException:
            await engine.dispose()  # __aexit__ does not run when __aenter__ fails
            raise
        self._engine = engine
        self._token = bind_session_factory(make_session_factory(engine))
        return self

    async def __aexit__(
        self,
        exc_type: type[BaseException] | None,
        exc: BaseException | None,
        tb: TracebackType | None,
    ) -> None:
        engine, token, self._engine, self._token = self._engine, self._token, None, None
        try:
            if token is not None:
                unbind_session_factory(token)
        finally:
            if engine is not None:
                await engine.dispose()
