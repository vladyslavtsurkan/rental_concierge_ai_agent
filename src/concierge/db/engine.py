"""Async engine and session factory, built from the POSTGRES_* settings.

The connection URL comes from `PostgresConfig.url`; Alembic uses it too, with a synchronous engine.
Application code uses the async engine: psycopg 3 is a native async driver, so there is no
thread pool behind it.
"""

from sqlalchemy import text
from sqlalchemy.exc import OperationalError
from sqlalchemy.ext.asyncio import (
    AsyncEngine,
    AsyncSession,
    async_sessionmaker,
    create_async_engine,
)

from concierge.settings import PostgresConfig, get_settings

from .errors import DatabaseUnavailableError


def make_async_engine() -> AsyncEngine:
    url = get_settings(PostgresConfig).url.get_secret_value()
    # pool_pre_ping: a long-running process should survive a dropped connection.
    return create_async_engine(url, pool_pre_ping=True)


def make_session_factory(engine: AsyncEngine) -> async_sessionmaker[AsyncSession]:
    # expire_on_commit=False: after commit, objects keep their values. With the default (True) any
    # attribute access after commit would trigger a lazy load, which fails in async code.
    return async_sessionmaker(engine, expire_on_commit=False)


async def check_connection(engine: AsyncEngine) -> None:
    """Fail fast with a readable error, instead of a driver traceback in the middle of a job."""
    try:
        async with engine.connect() as connection:
            await connection.execute(text("SELECT 1"))
    except OperationalError:
        raise DatabaseUnavailableError(engine.url.host, engine.url.port) from None
