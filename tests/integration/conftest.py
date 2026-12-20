"""Database fixtures: a throwaway `concierge_test` database on the docker compose Postgres.

Everything under tests/integration is marked `integration` (see tests/conftest.py) and is skipped
when Postgres is not running. The dev database is never touched.
"""

import os
from collections.abc import AsyncIterator, Callable, Iterator
from pathlib import Path
from typing import Any

import psycopg
import pytest
from alembic import command
from alembic.config import Config
from dotenv import dotenv_values
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker

from concierge.db.engine import make_async_engine, make_session_factory
from concierge.settings import ENV_FILE, get_settings

TEST_DB = "concierge_test"


def alembic_config(root: Path) -> Config:
    config = Config(str(root / "alembic.ini"))
    config.set_main_option("script_location", str(root / "migrations"))
    return config


@pytest.fixture(scope="session")
def pg_env() -> dict[str, str]:
    """POSTGRES_* values of the dev stack, read from .env (unit-test isolation hides them)."""
    values = {k: v for k, v in dotenv_values(ENV_FILE).items() if v and k.startswith("POSTGRES_")}
    values.setdefault("POSTGRES_HOST", "localhost")
    if not {"POSTGRES_USER", "POSTGRES_PASSWORD", "POSTGRES_DB"} <= values.keys():
        pytest.skip("POSTGRES_* not set in .env")
    return values


def _connect(pg_env: dict[str, str], dbname: str) -> psycopg.Connection:
    return psycopg.connect(
        host=pg_env["POSTGRES_HOST"],
        port=int(pg_env.get("POSTGRES_PORT", 5432)),
        user=pg_env["POSTGRES_USER"],
        password=pg_env["POSTGRES_PASSWORD"],
        dbname=dbname,
        autocommit=True,
        connect_timeout=3,
    )


@pytest.fixture(scope="session")
def test_database(pg_env: dict[str, str], pytestconfig: pytest.Config) -> str:
    """Drop and recreate `concierge_test`, then run the real migration on it."""
    try:
        with _connect(pg_env, pg_env["POSTGRES_DB"]) as admin:
            admin.execute(f"DROP DATABASE IF EXISTS {TEST_DB} WITH (FORCE)")
            admin.execute(f"CREATE DATABASE {TEST_DB}")
    except psycopg.OperationalError:
        pytest.skip("Postgres is not reachable (docker compose up -d)")

    saved = {k: os.environ.get(k) for k in (*pg_env, "POSTGRES_DB")}
    os.environ.update(pg_env)
    os.environ["POSTGRES_DB"] = TEST_DB
    get_settings.cache_clear()
    try:
        command.upgrade(alembic_config(pytestconfig.rootpath), "head")
    finally:
        for key, old in saved.items():
            if old is None:
                os.environ.pop(key, None)
            else:
                os.environ[key] = old
        get_settings.cache_clear()
    return TEST_DB


@pytest.fixture
def clean_db(
    test_database: str, pg_env: dict[str, str], monkeypatch: pytest.MonkeyPatch
) -> Iterator[None]:
    """Point POSTGRES_* at the test database and empty every table before the test."""
    for key, value in pg_env.items():
        monkeypatch.setenv(key, value)
    monkeypatch.setenv("POSTGRES_DB", test_database)
    get_settings.cache_clear()
    with _connect(pg_env, test_database) as conn:
        conn.execute(
            "TRUNCATE holds, saved_searches, events, reviews, calendar, listings, "
            "neighbourhoods, snapshots, embedding_cache CASCADE"
        )
    yield


@pytest.fixture
async def session_factory(clean_db: None) -> AsyncIterator[async_sessionmaker[AsyncSession]]:
    engine = make_async_engine()
    assert engine.url.database == TEST_DB  # never the dev database
    yield make_session_factory(engine)
    await engine.dispose()


@pytest.fixture
def sql(clean_db: None, pg_env: dict[str, str]) -> Callable[..., list[tuple[Any, ...]]]:
    """Run a read-only SQL statement on the test database with a separate, plain connection.

    Checking results through another connection also proves that the data is really committed.
    """

    def run(statement: str) -> list[tuple[Any, ...]]:
        with _connect(pg_env, TEST_DB) as conn:
            return conn.execute(statement).fetchall()

    return run


@pytest.fixture
def alembic_cfg(pytestconfig: pytest.Config) -> Config:
    return alembic_config(pytestconfig.rootpath)
