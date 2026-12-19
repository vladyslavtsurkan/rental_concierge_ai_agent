"""Load one table of one snapshot: read the CSV, validate rows, upsert the good ones, log the rest.

`TableLoader.load` is the loop every table shares (template method). A subclass names its file,
row model and key, and overrides only the hooks it needs:
- `skip(raw)`: drop a row before validation; counted as skipped, not as an error
- `extra_values()`: columns added to every row (snapshot_date)
- `check(values)`: a reject reason for a row that is valid alone but not in context
- `transform(values)`: the values to store (reviews: mask the text, drop the reviewer's name)
- `on_accepted(values)`: remember something about the loaded rows (listing ids for the calendar)
- `details()`: extra counters for the report (masking hits); counts only, never data

One table = one Unit of Work. If too many rows are rejected, `load` raises inside the block, the
Unit of Work rolls back, and a broken file never leaves half a table. Every write is an upsert on
the natural key (or an insert that skips existing keys, for append-only tables), so running it
again gives the same rows.

CSV reading and validation are plain synchronous CPU work inside the coroutine. That is fine for a
CLI that runs one task; a server would run ingestion in a worker, not on the request event loop.
"""

import itertools
from abc import ABC, abstractmethod
from collections import Counter
from datetime import date, timedelta
from pathlib import Path
from typing import Any, ClassVar

from pydantic import BaseModel, ValidationError

from concierge.db.repositories import BaseRepository
from concierge.db.uow import UnitOfWork
from concierge.schemas import TableStats
from concierge.utils.text.language import LanguageDetector
from concierge.utils.text.pii import CommentMasker, MaskResult

from .csvfile import ISO_DATE, open_csv
from .errors import IngestError
from .names import KnownNames
from .rejects import RejectLog, reject_reason
from .rows import CalendarRow, ListingRow, NeighbourhoodRow, ReviewRow

CHUNK_SIZE = 5000  # rows per upsert call
# review counters in the report: what the masker found, plus rows it could not resolve
COUNTER_KEYS = (
    *(name for name in MaskResult.model_fields if name != "text"),
    "language_unknown",
    "host_unknown",
)
CALENDAR_WINDOW_DAYS = 90  # days from the snapshot date
REVIEW_WINDOW_YEARS = 2  # years before the snapshot date


class TableLoader(ABC):
    table: ClassVar[str]
    file_name: ClassVar[str]
    row_model: ClassVar[type[BaseModel]]
    key_fields: ClassVar[tuple[str, ...]]  # names a row in the reject log; detects duplicates
    # Append-only: a row whose key exists is left untouched. Otherwise rows are upserted.
    append_only: ClassVar[bool] = False

    @abstractmethod
    def repository(self, uow: UnitOfWork) -> BaseRepository[Any]: ...

    def skip(self, raw: dict[str, str]) -> bool:
        return False

    def extra_values(self) -> dict[str, Any]:
        return {}

    def check(self, values: dict[str, Any]) -> str | None:
        return None

    def transform(self, values: dict[str, Any]) -> dict[str, Any]:
        return values

    def on_accepted(self, values: dict[str, Any]) -> None:
        return None

    def details(self) -> dict[str, int]:
        return {}

    async def load(self, folder: Path, *, reject_path: Path, max_reject_rate: float) -> TableStats:
        """Validate rows, upsert the valid ones in chunks, log the rest. One transaction."""
        # Plain ints in the hot loop (millions of rows); TableStats is built once at the end.
        read = skipped = loaded = rejected = 0
        seen: set[tuple[Any, ...]] = set()
        extra = self.extra_values()

        with RejectLog(reject_path) as rejects:
            async with UnitOfWork() as uow:
                repository = self.repository(uow)

                def reject(number: int, reason: str, raw: dict[str, str]) -> None:
                    nonlocal rejected
                    rejected += 1
                    rejects.add(number, reason, {k: raw.get(k, "") for k in self.key_fields})

                for batch_raw in itertools.batched(open_csv(folder / self.file_name), CHUNK_SIZE):
                    accepted: list[dict[str, Any]] = []
                    for raw in batch_raw:
                        read += 1
                        if self.skip(raw):
                            skipped += 1
                            continue
                        try:
                            values = self.row_model.model_validate(raw).model_dump()
                        except ValidationError as exc:
                            reject(read, reject_reason(exc), raw)
                            continue
                        values.update(extra)
                        if (reason := self.check(values)) is not None:
                            reject(read, reason, raw)
                            continue
                        key = tuple(values[name] for name in self.key_fields)
                        if key in seen:  # a repeated key in one statement makes ON CONFLICT fail
                            reject(read, "duplicate_key", raw)
                            continue
                        seen.add(key)
                        values = self.transform(values)
                        self.on_accepted(values)
                        accepted.append(values)
                    if self.append_only:
                        await repository.insert_missing(accepted)
                    else:
                        await repository.upsert_many(accepted)
                    loaded += len(accepted)

                stats = TableStats(
                    table=self.table,
                    read=read,
                    skipped=skipped,
                    loaded=loaded,
                    rejected=rejected,
                    details=self.details(),
                )
                if read == 0:
                    raise IngestError(f"{self.file_name} has no data rows")
                if stats.reject_rate > max_reject_rate:
                    # raising leaves the block with an exception: the Unit of Work rolls back
                    raise IngestError(
                        f"{self.table}: {rejected} of {read - skipped} rows "
                        f"rejected ({stats.reject_rate:.1%} > {max_reject_rate:.1%}); "
                        f"nothing was written. See {reject_path}"
                    )
        return stats


class NeighbourhoodLoader(TableLoader):
    """Shared by all snapshots: no snapshot_date, the last load wins."""

    table = "neighbourhoods"
    file_name = "neighbourhoods.csv"
    row_model = NeighbourhoodRow
    key_fields = ("neighbourhood",)

    def repository(self, uow: UnitOfWork) -> BaseRepository[Any]:
        return uow.neighbourhoods


class ListingLoader(TableLoader):
    """Rejects listings in unknown neighbourhoods; remembers the loaded ids for the calendar."""

    table = "listings"
    file_name = "listings.csv.gz"
    row_model = ListingRow
    key_fields = ("id",)

    def __init__(self, snapshot: date, known_neighbourhoods: set[str]) -> None:
        self.snapshot = snapshot
        self.known_neighbourhoods = known_neighbourhoods
        self.loaded_ids: set[int] = set()

    def repository(self, uow: UnitOfWork) -> BaseRepository[Any]:
        return uow.listings

    def extra_values(self) -> dict[str, Any]:
        return {"snapshot_date": self.snapshot}

    def check(self, values: dict[str, Any]) -> str | None:
        return (
            None
            if values["neighbourhood"] in self.known_neighbourhoods
            else "unknown_neighbourhood"
        )

    def on_accepted(self, values: dict[str, Any]) -> None:
        self.loaded_ids.add(values["id"])


class CalendarLoader(TableLoader):
    """Keeps the first 90 days only; rejects days of listings that were not loaded."""

    table = "calendar"
    file_name = "calendar.csv.gz"
    row_model = CalendarRow
    key_fields = ("listing_id", "date")

    def __init__(self, snapshot: date, listing_ids: set[int]) -> None:
        self.snapshot = snapshot
        self.listing_ids = listing_ids
        # ISO date strings compare correctly as text, so rows outside the window are dropped
        # before the (slower) validation.
        self._first = snapshot.isoformat()
        self._last = (snapshot + timedelta(days=CALENDAR_WINDOW_DAYS)).isoformat()

    def repository(self, uow: UnitOfWork) -> BaseRepository[Any]:
        return uow.calendar

    def extra_values(self) -> dict[str, Any]:
        return {"snapshot_date": self.snapshot}

    def skip(self, raw: dict[str, str]) -> bool:
        day = raw.get("date", "")
        if not ISO_DATE.fullmatch(day):
            return False  # not a date: do not skip it silently, let validation reject and log it
        return not (self._first <= day < self._last)

    def check(self, values: dict[str, Any]) -> str | None:
        return None if values["listing_id"] in self.listing_ids else "listing_not_loaded"


def _years_before(day: date, years: int) -> date:
    try:
        return day.replace(year=day.year - years)
    except ValueError:  # 29 February in a year that has no 29 February
        return day.replace(year=day.year - years, day=28)


class ReviewLoader(TableLoader):
    """Reviews of the last 2 years, with the reviewer's and the host's names masked.

    Raw names and the raw text exist only inside `transform`: it returns an explicit list of
    columns to store, so `reviewer_name` can never be passed on by accident. The reject log holds
    keys only, and the counters in `details` are counts.
    """

    table = "reviews"
    file_name = "reviews.csv.gz"
    row_model = ReviewRow
    key_fields = ("listing_id", "id")
    # The first version of a review wins and is never rewritten. A review edited between
    # snapshots would otherwise be rewritten twice on every full run. To apply new masking
    # rules, empty the table and load again.
    append_only = True

    def __init__(
        self,
        snapshot: date,
        names: KnownNames,
        *,
        masker: CommentMasker | None = None,
        detector: LanguageDetector | None = None,
    ) -> None:
        self.snapshot = snapshot
        self._names = names
        self._masker = masker or CommentMasker()
        self._detector = detector or LanguageDetector()
        self._first = self.window_start(snapshot).isoformat()
        self._counts = Counter(dict.fromkeys(COUNTER_KEYS, 0))

    def repository(self, uow: UnitOfWork) -> BaseRepository[Any]:
        return uow.reviews

    def extra_values(self) -> dict[str, Any]:
        return {"first_seen_snapshot": self.snapshot}

    def skip(self, raw: dict[str, str]) -> bool:
        day = raw.get("date", "")
        if not ISO_DATE.fullmatch(day):
            return False  # malformed: validation rejects and logs it
        return day < self._first

    def transform(self, values: dict[str, Any]) -> dict[str, Any]:
        listing_id = values["listing_id"]
        hosts = self._names.hosts(listing_id)
        renamed = self._names.guests(listing_id, values["id"])
        masked = self._masker.mask(
            values["comments"],
            guest_names=(values["reviewer_name"], *renamed),
            host_names=hosts,
        )
        language = self._detector.detect(masked.text)
        self._counts.update(masked.model_dump(exclude={"text"}))
        if language is None:
            self._counts["language_unknown"] += 1
        if not hosts:
            self._counts["host_unknown"] += 1
        return {
            "listing_id": values["listing_id"],
            "id": values["id"],
            "date": values["date"],
            "comment_masked": masked.text,
            "language": language,
            "first_seen_snapshot": values["first_seen_snapshot"],
        }

    def details(self) -> dict[str, int]:
        return dict(self._counts)

    @staticmethod
    def window_start(snapshot: date) -> date:
        """The first day of the review window of one snapshot (inclusive)."""
        return _years_before(snapshot, REVIEW_WINDOW_YEARS)
