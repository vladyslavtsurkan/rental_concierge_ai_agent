"""The ingestion use case: load every requested snapshot and report what happened.

Order and guarantees for one snapshot:
1. All source files must exist before anything is written.
2. The `snapshots` row is written first (foreign keys need the parent), with completed_at = NULL.
3. Neighbourhoods, then listings (unknown neighbourhood = reject), then calendar (listing not
   loaded = reject), then reviews (last 2 years, names masked). Each table is its own
   transaction: see `loaders.py`.
4. `completed_at` is set last. A snapshot with NULL completed_at is visibly unfinished.
"""

from collections.abc import Callable
from datetime import date
from pathlib import Path

from concierge.db.uow import UnitOfWork
from concierge.schemas import IngestReport, IngestRequest, SnapshotReport, TableStats
from concierge.sources import CITIES, LICENSE

from .errors import IngestError
from .loaders import (
    CalendarLoader,
    ListingLoader,
    NeighbourhoodLoader,
    ReviewLoader,
    TableLoader,
)
from .names import KnownNames


class IngestService:
    """Needs an open database: `async with Database():`, or `run_with_database` in the CLI."""

    async def run(
        self,
        request: IngestRequest,
        *,
        on_start: Callable[[date], None] | None = None,
        on_done: Callable[[SnapshotReport], None] | None = None,
    ) -> IngestReport:
        """Load the snapshots one after another, oldest first.

        `on_start` and `on_done` let a caller show progress without the service knowing how,
        or whether, anything is printed.
        """
        available = self._find_snapshots(request.data_dir, request.city)
        days = request.snapshots or available
        names = self._read_names(request, available)  # once, not once per snapshot
        reports: list[SnapshotReport] = []
        for day in days:
            if on_start is not None:
                on_start(day)
            report = await self.load_snapshot(request, day, names=names)
            reports.append(report)
            if on_done is not None:
                on_done(report)
        return IngestReport(city=request.city, snapshots=reports)

    async def load_snapshot(
        self,
        request: IngestRequest,
        day: date,
        *,
        names: KnownNames | None = None,
    ) -> SnapshotReport:
        source = CITIES[request.city]
        folder = request.data_dir / request.city / day.isoformat()
        files = (
            NeighbourhoodLoader.file_name,
            ListingLoader.file_name,
            CalendarLoader.file_name,
            ReviewLoader.file_name,
        )
        missing = [name for name in files if not (folder / name).is_file()]
        if missing:
            raise IngestError(f"{day}: missing {', '.join(missing)} in {folder}")
        rejects_dir = request.rejected_dir / day.isoformat()

        async def load(loader: TableLoader) -> TableStats:
            return await loader.load(
                folder,
                reject_path=rejects_dir / f"{loader.table}.jsonl",
                max_reject_rate=request.max_reject_rate,
            )

        # parent row first; a re-run resets completed_at until the load finishes again
        async with UnitOfWork() as uow:
            await uow.snapshots.mark_started(
                day,
                city=source.display_name,
                source_base_url=source.base_url.format(snapshot=day.isoformat()),
                license=LICENSE,
            )

        tables = [await load(NeighbourhoodLoader())]
        async with UnitOfWork() as uow:
            known_neighbourhoods = await uow.neighbourhoods.names()
        listings = ListingLoader(day, known_neighbourhoods=known_neighbourhoods)
        tables.append(await load(listings))
        tables.append(await load(CalendarLoader(day, listing_ids=listings.loaded_ids)))
        if names is None:
            available = self._find_snapshots(request.data_dir, request.city)
            names = self._read_names(request, available)
        tables.append(await load(ReviewLoader(day, names)))

        async with UnitOfWork() as uow:  # completed last
            await uow.snapshots.mark_completed(day)
        return SnapshotReport(snapshot=day, tables=tables)

    @staticmethod
    def _read_names(request: IngestRequest, days: list[date]) -> KnownNames:
        """Names from every snapshot folder on disk."""
        city_dir = request.data_dir / request.city
        since = min(ReviewLoader.window_start(day) for day in days)
        return KnownNames.read((city_dir / day.isoformat() for day in days), since)

    @staticmethod
    def _find_snapshots(data_dir: Path, city: str) -> list[date]:
        """Every folder under data/raw/<city>/ named like a date, oldest first."""
        city_dir = data_dir / city
        if not city_dir.is_dir():
            raise IngestError(f"no data folder for {city!r}: {city_dir}")
        found: list[date] = []
        for child in city_dir.iterdir():
            try:
                found.append(date.fromisoformat(child.name))
            except ValueError:
                continue
        if not found:
            raise IngestError(f"no snapshot folders (YYYY-MM-DD) in {city_dir}")
        return sorted(found)
