"""What the filter lookups mean in SQL, on real rows (the rejected inputs are tested in unit/db)."""

from datetime import UTC, datetime

import pytest

from concierge.db.uow import UnitOfWork


@pytest.fixture
async def searches(session_factory):
    rows = [
        {"name": "Cheap LOFT", "filters": {}},
        {"name": "loft by the lake", "filters": {}},
        {"name": "50% off", "filters": {}},
        {"name": "5000 off", "filters": {}},
        {"name": "Studio", "filters": {}, "last_checked_at": datetime(2026, 12, 1, tzinfo=UTC)},
    ]
    async with UnitOfWork(session_factory) as uow:
        for row in rows:
            await uow.saved_searches.create(row)
    return session_factory


async def names(session_factory, filters):
    async with UnitOfWork(session_factory) as uow:
        return sorted(r.name for r in await uow.saved_searches.get_all(filters, limit=100))


@pytest.mark.parametrize(
    ("filters", "expected"),
    [
        ({"name": "Studio"}, ["Studio"]),
        ({"name__exact": "studio"}, []),  # exact is case-sensitive
        ({"name__icontains": "loft"}, ["Cheap LOFT", "loft by the lake"]),
        ({"name__contains": "loft"}, ["loft by the lake"]),
        ({"name__istartswith": "LOFT"}, ["loft by the lake"]),
        ({"name__endswith": "off"}, ["50% off", "5000 off"]),
        ({"name__contains": "50%"}, ["50% off"]),  # % is literal, not a wildcard
        ({"name__contains": "_"}, []),  # _ is literal too
        ({"name__in": ["Studio", "50% off", "nope"]}, ["50% off", "Studio"]),
        ({"name__in": []}, []),  # empty IN matches nothing, no SQL error
        ({"name__not_in": ["Studio"]}, ["50% off", "5000 off", "Cheap LOFT", "loft by the lake"]),
        ({"last_checked_at__isnull": False}, ["Studio"]),
        ({"last_checked_at": None}, ["50% off", "5000 off", "Cheap LOFT", "loft by the lake"]),
        ({"last_checked_at__gte": datetime(2026, 11, 30, tzinfo=UTC)}, ["Studio"]),
        ({"name__icontains": "loft", "name__startswith": "C"}, ["Cheap LOFT"]),  # AND
        ({}, ["50% off", "5000 off", "Cheap LOFT", "Studio", "loft by the lake"]),
    ],
)
async def test_filters_match_the_right_rows(searches, filters, expected):
    assert await names(searches, filters) == sorted(expected)


async def test_a_column_named_like_a_parameter_can_be_written_and_filtered(searches):
    """`filters` is a column of saved_searches; with **kwargs it would clash with the parameter."""
    async with UnitOfWork(searches) as uow:
        row = await uow.saved_searches.create({"name": "x", "filters": {"max_price": 90}})
        updated = await uow.saved_searches.update(row.id, {"filters": {"max_price": 80}})
    assert updated.filters == {"max_price": 80}
