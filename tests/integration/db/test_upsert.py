"""upsert_many (bulk, idempotent) and upsert (one row, returned), on real tables."""

import uuid

import pytest
from sqlalchemy.exc import IntegrityError

from concierge.db.uow import UnitOfWork

EVENT_KEY = {"conflict_columns": ["idempotency_key"]}


async def test_upsert_many_updates_only_changed_rows(session_factory, sql):
    rows = [{"idempotency_key": f"k{n}", "type": "a", "payload": {}} for n in range(3)]
    async with UnitOfWork(session_factory) as uow:
        await uow.events.upsert_many(rows, conflict_columns=["idempotency_key"])
    before = sql("SELECT idempotency_key, xmin::text, updated_at, id FROM events ORDER BY 1")

    rows[1] = {**rows[1], "type": "changed"}
    async with UnitOfWork(session_factory) as uow:
        await uow.events.upsert_many(rows, conflict_columns=["idempotency_key"])
    after = sql("SELECT idempotency_key, xmin::text, updated_at, id FROM events ORDER BY 1")

    assert len(after) == 3  # no duplicates
    assert after[0] == before[0] and after[2] == before[2]  # unchanged rows were not rewritten
    assert after[1][1] != before[1][1]  # the changed row was
    assert after[1][2] > before[1][2]  # and its updated_at moved (onupdate does not run here)
    # Regression: a conflict on a non-primary-key column must never overwrite the primary key.
    assert [row[3] for row in after] == [row[3] for row in before]


async def test_upsert_many_rejects_bad_input(session_factory):
    async with UnitOfWork(session_factory) as uow:
        with pytest.raises(ValueError, match="no columns"):
            await uow.neighbourhoods.upsert_many([{"neighbourhood": "a", "colour": "red"}])
        with pytest.raises(ValueError, match="same keys"):
            await uow.neighbourhoods.upsert_many(
                [{"neighbourhood": "a", "neighbourhood_group": "g"}, {"neighbourhood": "b"}]
            )
        await uow.neighbourhoods.upsert_many([])  # nothing to do is fine


async def test_upsert_inserts_then_returns_the_same_row_without_rewriting_it(session_factory, sql):
    async with UnitOfWork(session_factory) as uow:
        first = await uow.events.upsert({"idempotency_key": "k", "type": "a"}, **EVENT_KEY)
    assert isinstance(first.id, uuid.UUID) and first.created_at is not None  # server defaults
    before = sql("SELECT xmin::text, updated_at FROM events")

    async with UnitOfWork(session_factory) as uow:  # same values: RETURNING is empty here
        again = await uow.events.upsert({"idempotency_key": "k", "type": "a"}, **EVENT_KEY)
    assert (again.id, again.type) == (first.id, "a")
    assert sql("SELECT xmin::text, updated_at FROM events") == before  # not rewritten


async def test_upsert_updates_a_changed_row_and_keeps_its_id(session_factory, sql):
    async with UnitOfWork(session_factory) as uow:
        first = await uow.events.upsert({"idempotency_key": "k", "type": "a"}, **EVENT_KEY)
    async with UnitOfWork(session_factory) as uow:
        changed = await uow.events.upsert({"idempotency_key": "k", "type": "b"}, **EVENT_KEY)
    assert (changed.id, changed.type) == (first.id, "b")
    assert changed.updated_at > first.updated_at
    assert sql("SELECT count(*), min(type) FROM events") == [(1, "b")]


async def test_upsert_refreshes_an_object_loaded_earlier_in_the_session(session_factory):
    async with UnitOfWork(session_factory) as uow:
        repo = uow.neighbourhoods
        loaded = await repo.create({"neighbourhood": "Fremont", "neighbourhood_group": "A"})
        returned = await repo.upsert({"neighbourhood": "Fremont", "neighbourhood_group": "B"})
        assert returned is loaded  # one object per row in a session (identity map)
        assert loaded.neighbourhood_group == "B"


async def test_upsert_with_a_composite_key(session_factory, seeded, listing_values):
    async with UnitOfWork(session_factory) as uow:
        created = await uow.listings.upsert(listing_values(7))
        unchanged = await uow.listings.upsert(listing_values(7))  # read back by (snapshot_date, id)
        assert unchanged is created and unchanged.name == "Listing 7"


async def test_upsert_with_keys_only_still_needs_the_required_columns(session_factory):
    """Postgres checks NOT NULL before it looks for a conflict, even if the row exists."""
    async with UnitOfWork(session_factory) as uow:
        await uow.neighbourhoods.create({"neighbourhood": "Fremont", "neighbourhood_group": "G"})
    with pytest.raises(IntegrityError, match="not-null"):
        async with UnitOfWork(session_factory) as uow:
            await uow.neighbourhoods.upsert({"neighbourhood": "Fremont"})


async def test_upsert_needs_the_key_columns(session_factory):
    async with UnitOfWork(session_factory) as uow:
        with pytest.raises(ValueError, match=r"needs the key column\(s\) \['id'\]"):
            await uow.events.upsert({"idempotency_key": "k", "type": "a"})  # default key is id
        with pytest.raises(ValueError, match="needs the key column"):
            await uow.events.upsert_many([{"type": "a"}], **EVENT_KEY)
        with pytest.raises(ValueError, match="no columns"):
            await uow.events.upsert({"idempotency_key": "k", "colour": "red"}, **EVENT_KEY)


async def test_insert_missing_adds_new_rows_and_leaves_existing_ones_alone(session_factory, sql):
    first = {"idempotency_key": "k", "type": "first", "payload": {"n": 1}}
    async with UnitOfWork(session_factory) as uow:
        await uow.events.insert_missing([first], **EVENT_KEY)
    before = sql("SELECT type, payload::text, xmin::text FROM events")

    changed = {**first, "type": "later", "payload": {"n": 2}}
    new = {"idempotency_key": "other", "type": "new", "payload": {}}
    async with UnitOfWork(session_factory) as uow:
        await uow.events.insert_missing([changed, new], **EVENT_KEY)

    assert (
        sql("SELECT type, payload::text, xmin::text FROM events WHERE idempotency_key = 'k'")
        == before
    )
    assert sql("SELECT count(*) FROM events") == [(2,)]


async def test_insert_missing_needs_the_key_and_known_columns(session_factory):
    async with UnitOfWork(session_factory) as uow:
        with pytest.raises(ValueError, match="needs the key column"):
            await uow.events.insert_missing([{"type": "a"}], **EVENT_KEY)
        with pytest.raises(ValueError, match="no columns"):
            await uow.events.insert_missing(
                [{"idempotency_key": "k", "colour": "red"}], **EVENT_KEY
            )
        with pytest.raises(ValueError, match="same keys"):
            await uow.events.insert_missing(
                [{"idempotency_key": "a", "type": "x"}, {"idempotency_key": "b"}], **EVENT_KEY
            )
