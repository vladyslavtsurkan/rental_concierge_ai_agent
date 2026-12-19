"""The generic repository on real tables: ids, timestamps, CRUD, paging, keys, constraints."""

import uuid
from datetime import date

import pytest
from sqlalchemy.exc import IntegrityError

from concierge.db.uow import UnitOfWork


async def test_ids_are_uuid_v7_and_time_ordered(session_factory):
    async with UnitOfWork(session_factory) as uow:
        created = [
            await uow.saved_searches.create({"name": f"s{n}", "filters": {}}) for n in range(5)
        ]
    ids = [row.id for row in created]
    assert all(isinstance(i, uuid.UUID) and i.version == 7 for i in ids)
    assert ids == sorted(ids)  # v7 starts with a timestamp, so ids created in order sort in order


async def test_timestamps_are_set_and_updated_at_moves_on_update(session_factory):
    async with UnitOfWork(session_factory) as uow:
        row = await uow.saved_searches.create({"name": "old", "filters": {}})
        pk, created, first_updated = row.id, row.created_at, row.updated_at
    assert created is not None and first_updated is not None

    async with UnitOfWork(session_factory) as uow:  # now() is per transaction, so use a new one
        changed = await uow.saved_searches.update(pk, {"name": "new"})
    assert changed is not None
    assert changed.created_at == created
    assert changed.updated_at > first_updated


async def test_crud_on_neighbourhoods(session_factory):
    async with UnitOfWork(session_factory) as uow:
        repo = uow.neighbourhoods
        await repo.create({"neighbourhood": "Fremont", "neighbourhood_group": "Lake Union"})
        assert (await repo.get("Fremont")).neighbourhood_group == "Lake Union"
        assert await repo.get("Nowhere") is None

        updated = await repo.update("Fremont", {"neighbourhood_group": "Other"})
        assert updated.neighbourhood_group == "Other"
        assert await repo.update("Nowhere", {"neighbourhood_group": "x"}) is None
        with pytest.raises(ValueError, match="no column 'colour'"):
            await repo.update("Fremont", {"colour": "red"})

        assert await repo.delete("Fremont") is True
        assert await repo.delete("Fremont") is False
        assert await repo.get("Fremont") is None


async def test_get_all_needs_a_limit_and_pages_in_stable_order(session_factory):
    async with UnitOfWork(session_factory) as uow:
        repo = uow.neighbourhoods
        await repo.upsert_many(
            [
                {"neighbourhood": name, "neighbourhood_group": "A" if n < 3 else "B"}
                for n, name in enumerate("edcba")
            ]
        )
        first = [r.neighbourhood for r in await repo.get_all(limit=2)]
        second = [r.neighbourhood for r in await repo.get_all(limit=2, offset=2)]
        assert first == ["a", "b"]  # ordered by primary key, not by insertion order
        assert second == ["c", "d"]
        in_a = await repo.get_all({"neighbourhood_group": "A"}, limit=10)
        assert sorted(r.neighbourhood for r in in_a) == ["c", "d", "e"]
        with pytest.raises(ValueError, match="limit"):
            await repo.get_all(limit=0)


async def test_get_with_a_composite_key(session_factory, seeded, listing_values):
    async with UnitOfWork(session_factory) as uow:
        await uow.listings.upsert_many([listing_values(7)])
        found = await uow.listings.get((date(2026, 9, 20), 7))  # key-column order
        assert found is not None and found.name == "Listing 7"


async def test_a_key_of_the_wrong_length_is_rejected(session_factory):
    async with UnitOfWork(session_factory) as uow:
        with pytest.raises(ValueError, match="key of 2 column"):
            await uow.listings.get(7)  # listings are keyed by (snapshot_date, id)
        with pytest.raises(ValueError, match="key of 1 column"):
            await uow.neighbourhoods.get(("a", "b"))


async def test_a_row_loaded_earlier_in_the_session_follows_update_and_delete(session_factory):
    """Statements change the database, not Python objects. The session must not serve stale ones."""
    async with UnitOfWork(session_factory) as uow:
        repo = uow.neighbourhoods
        await repo.create({"neighbourhood": "Fremont", "neighbourhood_group": "Lake Union"})
        loaded = await repo.get("Fremont")
        await repo.update("Fremont", {"neighbourhood_group": "Other"})
        assert (await repo.get("Fremont")).neighbourhood_group == "Other"
        assert loaded.neighbourhood_group == "Other"  # the same object, kept in step
        await repo.delete("Fremont")
        assert await repo.get("Fremont") is None


async def test_add_if_absent_is_idempotent(session_factory, sql):
    async with UnitOfWork(session_factory) as uow:
        assert await uow.events.add_if_absent(idempotency_key="drop-1", type="price_drop") is True
        assert await uow.events.add_if_absent(idempotency_key="drop-1", type="price_drop") is False
    assert sql("SELECT count(*) FROM events") == [(1,)]


async def test_overlapping_active_holds_are_rejected(session_factory, sql, seeded, listing_values):
    async with UnitOfWork(session_factory) as uow:
        await uow.listings.upsert_many([listing_values(7)])
        hold = {"listing_id": 7, "snapshot_date": date(2026, 9, 20), "guests": 2}
        first = await uow.holds.create(
            {"check_in": date(2026, 10, 10), "check_out": date(2026, 10, 15), **hold}
        )
        assert first.id.version == 7 and first.status == "active"
        await uow.holds.create(
            {"check_in": date(2026, 10, 15), "check_out": date(2026, 10, 18), **hold}
        )

    with pytest.raises(IntegrityError, match="holds_no_overlap"):
        async with UnitOfWork(session_factory) as uow:
            await uow.holds.create(
                {"check_in": date(2026, 10, 12), "check_out": date(2026, 10, 20), **hold}
            )
    assert sql("SELECT count(*) FROM holds") == [(2,)]
