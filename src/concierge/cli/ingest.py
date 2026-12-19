from datetime import date
from pathlib import Path
from typing import Annotated

import typer

from concierge.schemas import IngestRequest, SnapshotReport
from concierge.services.ingestion import IngestService
from concierge.sources import DEFAULT_DATA_DIR, DEFAULT_REJECTED_DIR

from .errors import handle_errors
from .runner import run_with_database


def _show_done(report: SnapshotReport) -> None:
    for stats in report.tables:
        typer.echo(
            f"  {stats.table:<15} read {stats.read:>9,}  skipped {stats.skipped:>9,}  "
            f"loaded {stats.loaded:>9,}  rejected {stats.rejected:>6,}"
        )
        if stats.details:  # counts only, never data
            typer.echo(
                "    " + ", ".join(f"{name} {count:,}" for name, count in stats.details.items())
            )


@handle_errors
def ingest(
    snapshot: Annotated[
        list[str] | None,
        typer.Option(help="Snapshot date YYYY-MM-DD. Repeat for several. Default: all found."),
    ] = None,
    city: Annotated[str, typer.Option(help="City folder under the data directory.")] = "seattle",
    data_dir: Annotated[Path, typer.Option(help="Folder with the raw Inside Airbnb files.")] = (
        DEFAULT_DATA_DIR
    ),
    rejected_dir: Annotated[Path, typer.Option(help="Where rejected-row logs are written.")] = (
        DEFAULT_REJECTED_DIR
    ),
    max_reject_rate: Annotated[
        float, typer.Option(help="Roll a table back above this share of bad rows (0 to 1).")
    ] = 0.05,
) -> None:
    """Load Inside Airbnb CSVs (neighbourhoods, listings, calendar, reviews) into Postgres.

    Safe to run again: every write is an upsert on the natural key.
    """
    request = IngestRequest(
        city=city,
        snapshots=snapshot or [],
        data_dir=data_dir,
        rejected_dir=rejected_dir,
        max_reject_rate=max_reject_rate,
    )

    def show_start(day: date) -> None:
        typer.echo(f"== {request.city} {day}")

    run_with_database(IngestService().run, request, on_start=show_start, on_done=_show_done)
