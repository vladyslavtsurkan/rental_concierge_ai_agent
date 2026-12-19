"""IngestService: every snapshot found is loaded in order, and the callbacks fire in order."""

from datetime import date

from concierge.bootstrap import Database
from concierge.schemas import IngestRequest
from concierge.services.ingestion import IngestService


async def test_service_reports_every_snapshot_and_calls_back_in_order(
    sql, tmp_path, write_snapshot, listing_row, calendar_row
):
    raw, rej = tmp_path / "raw", tmp_path / "rej"
    for snap in (date(2026, 6, 15), date(2026, 9, 20)):
        write_snapshot(raw, [listing_row(1)], [calendar_row(1, snap.isoformat())], snapshot=snap)
    events: list[str] = []
    request = IngestRequest(data_dir=raw, rejected_dir=rej)  # no snapshots given: find them

    async with Database():
        report = await IngestService().run(
            request,
            on_start=lambda day: events.append(f"start {day}"),
            on_done=lambda r: events.append(f"done {r.snapshot}"),
        )

    assert [r.snapshot for r in report.snapshots] == [date(2026, 6, 15), date(2026, 9, 20)]
    assert events == [
        "start 2026-06-15", "done 2026-06-15", "start 2026-09-20", "done 2026-09-20",
    ]  # fmt: skip
    tables = {t.table: t for t in report.snapshots[1].tables}
    assert (tables["listings"].loaded, tables["calendar"].loaded) == (1, 1)
    assert sql("SELECT count(*) FROM snapshots WHERE completed_at IS NOT NULL") == [(2,)]
