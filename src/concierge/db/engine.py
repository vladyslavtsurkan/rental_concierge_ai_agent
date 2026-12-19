"""Database URL, async engine and session factory, built from the POSTGRES_* settings.

Alembic stays synchronous and only needs `database_url()`. Application code uses the async engine:
psycopg 3 is a native async driver, so there is no thread pool behind it.
"""

from sqlalchemy import text
from sqlalchemy.engine import URL
from sqlalchemy.exc import OperationalError
from sqlalchemy.ext.asyncio import (
    AsyncEngine,
    AsyncSession,
    async_sessionmaker,
    create_async_engine,
)

from concierge.settings import PostgresConfig, get_settings

from .errors import DatabaseUnavailableError


def database_url(database: str | None = None) -> URL:
    """Build the connection URL. `database` overrides POSTGRES_DB (used by the test database)."""
    pg = get_settings(PostgresConfig)
    return URL.create(
        "postgresql+psycopg",
        username=pg.user,
        password=pg.password.get_secret_value(),
        host=pg.host,
        port=pg.port,
        database=database or pg.db,
    )


def make_async_engine(database: str | None = None) -> AsyncEngine:
    # pool_pre_ping: a long-running process should survive a dropped connection.
    return create_async_engine(database_url(database), pool_pre_ping=True)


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
