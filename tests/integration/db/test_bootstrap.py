"""Database(): the composition root, and how UnitOfWork() finds its session factory."""

import pytest

from concierge.bootstrap import Database
from concierge.db.errors import DatabaseUnavailableError
from concierge.db.uow import UnitOfWork


async def test_unit_of_work_needs_an_open_database(clean_db):
    with pytest.raises(RuntimeError, match="Database"):
        async with UnitOfWork():
            pass


async def test_unit_of_work_works_inside_open_database_and_not_after(clean_db, sql):
    async with Database():
        async with UnitOfWork() as uow:
            await uow.saved_searches.create({"name": "inside", "filters": {}})
    assert sql("SELECT name FROM saved_searches") == [("inside",)]
    with pytest.raises(RuntimeError, match="Database"):  # unbound again after the block
        async with UnitOfWork():
            pass


async def test_the_session_factory_is_unbound_even_if_the_block_fails(clean_db):
    with pytest.raises(ValueError, match="boom"):
        async with Database():
            raise ValueError("boom")
    with pytest.raises(RuntimeError, match="Database"):
        async with UnitOfWork():
            pass


async def test_an_explicit_factory_wins_over_the_open_database(clean_db, session_factory, sql):
    async with Database():
        async with UnitOfWork(session_factory) as uow:  # explicit, e.g. a test double
            await uow.saved_searches.create({"name": "explicit", "filters": {}})
    assert sql("SELECT count(*) FROM saved_searches") == [(1,)]


async def test_unreachable_postgres_is_a_readable_error(clean_db, monkeypatch):
    from concierge.settings import get_settings

    monkeypatch.setenv("POSTGRES_PORT", "1")  # nothing listens there
    get_settings.cache_clear()
    with pytest.raises(DatabaseUnavailableError, match="localhost:1"):
        async with Database():
            pytest.fail("the block must not run")


async def test_database_cannot_be_opened_twice_at_once(clean_db):
    database = Database()
    async with database:
        with pytest.raises(RuntimeError, match="already open"):
            await database.__aenter__()
    async with database:  # sequential reuse after leaving is fine
        pass


async def test_engine_is_disposed_when_the_start_up_check_fails(clean_db, monkeypatch):
    """`__aexit__` does not run when `__aenter__` raises, so `__aenter__` must clean up itself."""

    class StubEngine:
        disposed = False

        async def dispose(self):
            self.disposed = True

    engine = StubEngine()

    async def failing_check(_engine):
        raise DatabaseUnavailableError("localhost", 5432)

    monkeypatch.setattr("concierge.bootstrap.make_async_engine", lambda: engine)
    monkeypatch.setattr("concierge.bootstrap.check_connection", failing_check)

    with pytest.raises(DatabaseUnavailableError):
        async with Database():
            pytest.fail("the block must not run")
    assert engine.disposed is True
