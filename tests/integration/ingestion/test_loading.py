"""IngestService.load_snapshot on real Postgres: values, rejects, reruns, rollback, 2 snapshots."""

from datetime import date
from decimal import Decimal

import pytest

from concierge.services.ingestion import IngestError


async def test_first_load(sql, source, tmp_path, run_ingest):
    stats = {s.table: s for s in await run_ingest(source, tmp_path / "rej")}

    assert (stats["neighbourhoods"].read, stats["neighbourhoods"].loaded) == (2, 2)
    listings = stats["listings"]
    assert (listings.read, listings.loaded, listings.rejected) == (4, 2, 2)
    calendar = stats["calendar"]
    assert calendar.read == 10
    assert calendar.skipped == 2  # outside the 90-day window: not an error
    assert calendar.loaded == 4  # (1, 09-20), (1, 09-21), (1, 12-18), (2, 09-25)
    assert calendar.rejected == 4  # listing 3, listing 99, duplicate key, malformed date

    assert sql("SELECT price FROM listings WHERE id = 1") == [(Decimal("1234.00"),)]
    assert sql("SELECT price FROM listings WHERE id = 2") == [(None,)]  # empty is NULL, not 0
    assert sql("SELECT amenities FROM listings WHERE id = 1") == [(["Wifi", "Kitchen"],)]
    assert sql("SELECT count(*) FROM calendar WHERE date >= snapshot_date + 90") == [(0,)]
    assert sql("SELECT completed_at IS NOT NULL, license FROM snapshots") == [(True, "CC BY 4.0")]


async def test_reject_log_has_reasons_and_keys_but_no_source_text(
    clean_db, source, tmp_path, run_ingest, reject_lines, snapshot_date
):
    rejected = tmp_path / "rej"
    await run_ingest(source, rejected)

    listings = {r["reason"]: r for r in reject_lines(rejected, "listings")}
    assert listings["latitude:less_than_equal"]["key"] == {"id": "3"}
    assert listings["unknown_neighbourhood"]["key"] == {"id": "4"}
    assert sorted(r["reason"] for r in reject_lines(rejected, "calendar")) == [
        "date:date_from_datetime_parsing",
        "duplicate_key",
        "listing_not_loaded",
        "listing_not_loaded",
    ]
    for table in ("neighbourhoods", "listings", "calendar"):
        raw = (rejected / snapshot_date.isoformat() / f"{table}.jsonl").read_text()
        assert "SECRET-TEXT-NOT-FOR-LOGS" not in raw
        assert "999" not in raw  # the bad latitude value itself is not logged


async def test_second_run_changes_nothing(sql, source, tmp_path, run_ingest):
    """The phase criterion: running ingest twice gives no duplicates and rewrites nothing."""
    counts_sql = (
        "SELECT (SELECT count(*) FROM listings), (SELECT count(*) FROM calendar), "
        "(SELECT count(*) FROM neighbourhoods), (SELECT count(*) FROM snapshots)"
    )
    # xmin is the id of the transaction that wrote each row version
    versions_sql = (
        "SELECT 'l', id::text, xmin::text FROM listings UNION ALL "
        "SELECT 'c', listing_id::text || date::text, xmin::text FROM calendar ORDER BY 1, 2"
    )
    await run_ingest(source, tmp_path / "rej")
    counts, versions = sql(counts_sql), sql(versions_sql)

    await run_ingest(source, tmp_path / "rej")
    assert sql(counts_sql) == counts
    assert sql(versions_sql) == versions  # same xmin: rows were not rewritten, so no table bloat


async def test_changed_source_value_is_updated(
    sql, tmp_path, run_ingest, write_snapshot, listing_row, calendar_row
):
    for n, price in enumerate(("$100.00", "$250.00")):
        raw = tmp_path / f"raw{n}"
        write_snapshot(raw, [listing_row(1, price=price)], [calendar_row(1, "2026-09-20")])
        await run_ingest(raw, tmp_path / "rej")
    assert sql("SELECT count(*), max(price) FROM listings") == [(1, Decimal("250.00"))]


async def test_too_many_rejects_roll_the_table_back(
    sql, tmp_path, run_ingest, reject_lines, write_snapshot, listing_row, calendar_row
):
    raw = tmp_path / "raw"
    write_snapshot(
        raw,
        [listing_row(1), listing_row(2, latitude="999"), listing_row(3, latitude="999")],
        [calendar_row(1, "2026-09-20")],
    )
    with pytest.raises(IngestError, match=r"listings: 2 of 3 rows rejected"):
        await run_ingest(raw, tmp_path / "rej", max_reject_rate=0.05)
    assert sql("SELECT count(*) FROM listings") == [(0,)]  # nothing half-written
    assert sql("SELECT count(*) FROM calendar") == [(0,)]
    assert sql("SELECT completed_at IS NULL FROM snapshots") == [(True,)]  # visibly unfinished
    assert len(reject_lines(tmp_path / "rej", "listings")) == 2  # the log survives the rollback


async def test_missing_file_is_a_clear_error(sql, source, tmp_path, run_ingest, snapshot_date):
    (source / "seattle" / snapshot_date.isoformat() / "calendar.csv.gz").unlink()
    with pytest.raises(IngestError, match="missing calendar.csv.gz"):
        await run_ingest(source, tmp_path / "rej")
    assert sql("SELECT count(*) FROM snapshots") == [(0,)]  # failed before writing anything


async def test_two_snapshots_live_side_by_side(
    sql, tmp_path, run_ingest, write_snapshot, listing_row, calendar_row
):
    raw = tmp_path / "raw"
    for snap, price in ((date(2026, 6, 15), "$100.00"), (date(2026, 9, 20), "$120.00")):
        write_snapshot(
            raw, [listing_row(1, price=price)], [calendar_row(1, snap.isoformat())], snapshot=snap
        )
        await run_ingest(raw, tmp_path / "rej", snapshot=snap)
    assert sql("SELECT count(*) FROM listings") == [(2,)]  # same id, one row per snapshot
    assert sql("SELECT count(*) FROM neighbourhoods") == [(2,)]  # shared, not duplicated
    assert sql("SELECT snapshot_date::text, price FROM listings ORDER BY 1") == [
        ("2026-06-15", Decimal("100.00")),
        ("2026-09-20", Decimal("120.00")),
    ]
