"""Loader hooks on their own, no database: which rows are skipped, rejected or remembered."""

from datetime import date

import pytest

from concierge.services.ingestion.loaders import (
    CalendarLoader,
    ListingLoader,
    NeighbourhoodLoader,
    TableLoader,
)

SNAPSHOT = date(2026, 9, 20)


@pytest.mark.parametrize(
    ("day", "skipped"),
    [
        ("2026-09-19", True),  # before the snapshot
        ("2026-09-20", False),  # day 0
        ("2026-12-18", False),  # day 89: the last day inside the window
        ("2026-12-19", True),  # day 90: outside
        ("not-a-date", False),  # malformed: never skipped silently, validation rejects and logs it
        ("", False),
    ],
)
def test_calendar_keeps_a_90_day_window_and_never_skips_a_malformed_date(day, skipped):
    assert CalendarLoader(SNAPSHOT, listing_ids=set()).skip({"date": day}) is skipped


def test_calendar_rejects_days_of_listings_that_were_not_loaded():
    loader = CalendarLoader(SNAPSHOT, listing_ids={1})
    assert loader.check({"listing_id": 1}) is None
    assert loader.check({"listing_id": 2}) == "listing_not_loaded"


def test_listing_rejects_unknown_neighbourhoods_and_remembers_loaded_ids():
    loader = ListingLoader(SNAPSHOT, known_neighbourhoods={"Fremont"})
    assert loader.check({"neighbourhood": "Fremont"}) is None
    assert loader.check({"neighbourhood": "Atlantis"}) == "unknown_neighbourhood"
    loader.on_accepted({"id": 7})
    loader.on_accepted({"id": 9})
    assert loader.loaded_ids == {7, 9}


def test_snapshot_tables_get_the_snapshot_date_and_neighbourhoods_do_not():
    assert ListingLoader(SNAPSHOT, set()).extra_values() == {"snapshot_date": SNAPSHOT}
    assert CalendarLoader(SNAPSHOT, set()).extra_values() == {"snapshot_date": SNAPSHOT}
    assert NeighbourhoodLoader().extra_values() == {}  # shared by all snapshots


def test_neighbourhoods_use_the_default_hooks():
    loader = NeighbourhoodLoader()
    assert loader.skip({"neighbourhood": "x"}) is False
    assert loader.check({"neighbourhood": "x"}) is None


def test_every_loader_keys_rows_by_validated_columns():
    for loader in (NeighbourhoodLoader, ListingLoader, CalendarLoader):
        assert loader.file_name and loader.key_fields
        assert set(loader.key_fields) <= set(loader.row_model.model_fields), loader.__name__


def test_a_loader_must_say_which_repository_it_writes_to():
    with pytest.raises(TypeError, match="repository"):
        TableLoader()  # abstract: no repository()
