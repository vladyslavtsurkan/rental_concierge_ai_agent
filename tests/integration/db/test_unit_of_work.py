"""UnitOfWork: commit on a clean exit, rollback on an exception, one shared transaction."""

import pytest

from concierge.db.uow import UnitOfWork


async def test_leaving_the_block_normally_commits(session_factory, sql):
    async with UnitOfWork(session_factory) as uow:
        await uow.saved_searches.create({"name": "cheap", "filters": {"max_price": 100}})
    assert sql("SELECT name FROM saved_searches") == [("cheap",)]


async def test_explicit_rollback_then_leaving_writes_nothing(session_factory, sql):
    async with UnitOfWork(session_factory) as uow:
        await uow.saved_searches.create({"name": "aborted", "filters": {}})
        await uow.rollback()
    assert sql("SELECT count(*) FROM saved_searches") == [(0,)]


async def test_a_commit_in_the_middle_keeps_that_part_when_a_later_part_fails(session_factory, sql):
    with pytest.raises(RuntimeError, match="boom"):
        async with UnitOfWork(session_factory) as uow:
            await uow.saved_searches.create({"name": "kept", "filters": {}})
            await uow.commit()
            await uow.saved_searches.create({"name": "lost", "filters": {}})
            await uow.session.flush()
            raise RuntimeError("boom")
    assert sql("SELECT name FROM saved_searches") == [("kept",)]


async def test_a_failing_commit_on_exit_saves_nothing_and_releases_the_session(
    session_factory, sql
):
    from sqlalchemy.exc import IntegrityError

    with pytest.raises(IntegrityError):
        async with UnitOfWork(session_factory) as uow:
            await uow.events.create({"type": "x", "idempotency_key": "same"})
            await uow.events.create(
                {"type": "y", "idempotency_key": "same"}
            )  # unique key: fails on flush
    assert sql("SELECT count(*) FROM events") == [(0,)]
    async with UnitOfWork(session_factory) as uow:  # the pool still hands out a working session
        await uow.events.create({"type": "z", "idempotency_key": "other"})
    assert sql("SELECT count(*) FROM events") == [(1,)]


async def test_exception_rolls_back_everything_in_the_block(session_factory, sql):
    with pytest.raises(RuntimeError, match="boom"):
        async with UnitOfWork(session_factory) as uow:
            await uow.saved_searches.create({"name": "a", "filters": {}})
            await uow.events.create({"type": "x", "idempotency_key": "k1"})  # same transaction
            await uow.session.flush()
            raise RuntimeError("boom")
    assert sql("SELECT (SELECT count(*) FROM saved_searches), (SELECT count(*) FROM events)") == [
        (0, 0)
    ]


async def test_repositories_share_one_transaction(session_factory, sql):
    async with UnitOfWork(session_factory) as uow:
        await uow.saved_searches.create({"name": "a", "filters": {}})
        await uow.events.create({"type": "x", "idempotency_key": "k1"})
    assert sql("SELECT (SELECT count(*) FROM saved_searches), (SELECT count(*) FROM events)") == [
        (1, 1)
    ]


async def test_unit_of_work_is_not_reusable_while_open_or_outside_a_block(session_factory):
    uow = UnitOfWork(session_factory)
    with pytest.raises(RuntimeError, match="inside 'async with'"):
        _ = uow.session
    async with uow:
        with pytest.raises(RuntimeError, match="already open"):
            await uow.__aenter__()
    async with uow:  # sequential reuse after leaving is fine
        pass
