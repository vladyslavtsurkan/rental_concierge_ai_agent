"""Fixtures for the ingest tests: tiny synthetic CSV snapshots (no real data, no real names).

Helpers are factory fixtures: a fixture that returns a function, so a test asks for exactly what it
uses (`listing_row(3, price="")`) and nothing is imported from a conftest.
"""

import csv
import gzip
import json
from datetime import date
from pathlib import Path

import pytest

from concierge.bootstrap import Database
from concierge.schemas import IngestRequest
from concierge.services.ingestion import IngestService

SNAPSHOT = date(2026, 9, 20)


LISTING_COLUMNS = [
    "id", "name", "listing_url", "property_type", "room_type", "accommodates", "amenities",
    "price", "neighbourhood_cleansed", "latitude", "longitude", "description", "host_name",
]  # fmt: skip
REVIEW_COLUMNS = ["listing_id", "id", "date", "reviewer_id", "reviewer_name", "comments"]


@pytest.fixture
def snapshot_date() -> date:
    return SNAPSHOT


@pytest.fixture
def listing_row():
    """Factory: a valid raw listing row (all strings, like csv.DictReader gives)."""

    def make(listing_id: int, **overrides: str) -> dict[str, str]:
        row = {
            "id": str(listing_id),
            "name": f"Listing {listing_id}",
            "listing_url": f"https://example.test/rooms/{listing_id}",
            "property_type": "Entire home",
            "room_type": "Entire home/apt",
            "accommodates": "2",
            "amenities": '["Wifi", "Kitchen"]',
            "price": "$100.00",
            "neighbourhood_cleansed": "Fremont",
            "latitude": "47.65",
            "longitude": "-122.35",
            "description": "Nice place",
            "host_name": "Hostname",
        }
        row.update(overrides)
        return row

    return make


@pytest.fixture
def review_row():
    """Factory: one raw review row. Names here are made up."""

    def make(listing_id: int, review_id: int, day: str = "2026-09-01", **overrides: str):
        row = {
            "listing_id": str(listing_id),
            "id": str(review_id),
            "date": day,
            "reviewer_id": f"9{review_id}",
            "reviewer_name": "Guesty",
            "comments": "Lovely stay, would come back.",
        }
        row.update(overrides)
        return row

    return make


@pytest.fixture
def calendar_row():
    """Factory: one raw calendar row."""

    def make(listing_id: int, day: str, available: str = "t") -> dict[str, str]:
        return {
            "listing_id": str(listing_id),
            "date": day,
            "available": available,
            "minimum_nights": "2",
            "maximum_nights": "30",
        }

    return make


@pytest.fixture
def write_snapshot(review_row):
    """Factory: write one snapshot's four CSV files under `root/seattle/<date>/`.

    `reviews=None` writes one harmless review, because ingest refuses a file with no rows.
    """

    def make(
        root: Path,
        listings: list[dict[str, str]],
        calendar: list[dict[str, str]],
        neighbourhoods: tuple[tuple[str, str], ...] = (
            ("Fremont", "Lake Union"),
            ("Ballard", "NW"),
        ),
        snapshot: date = SNAPSHOT,
        reviews: list[dict[str, str]] | None = None,
    ) -> Path:
        folder = root / "seattle" / snapshot.isoformat()
        folder.mkdir(parents=True)
        with (folder / "neighbourhoods.csv").open("w", newline="", encoding="utf-8") as handle:
            writer = csv.writer(handle)
            writer.writerow(["neighbourhood_group", "neighbourhood"])
            writer.writerows((group, name) for name, group in neighbourhoods)
        with gzip.open(folder / "listings.csv.gz", "wt", newline="", encoding="utf-8") as handle:
            writer = csv.DictWriter(handle, fieldnames=LISTING_COLUMNS)
            writer.writeheader()
            writer.writerows(listings)
        cal_columns = ["listing_id", "date", "available", "minimum_nights", "maximum_nights"]
        with gzip.open(folder / "calendar.csv.gz", "wt", newline="", encoding="utf-8") as handle:
            writer = csv.DictWriter(handle, fieldnames=cal_columns)
            writer.writeheader()
            writer.writerows(calendar)
        with gzip.open(folder / "reviews.csv.gz", "wt", newline="", encoding="utf-8") as handle:
            writer = csv.DictWriter(handle, fieldnames=REVIEW_COLUMNS)
            writer.writeheader()
            writer.writerows([review_row(1, 1)] if reviews is None else reviews)
        return folder

    return make


@pytest.fixture
def source(tmp_path: Path, listing_row, calendar_row, write_snapshot) -> Path:
    """Four listings (one bad latitude, one no price, one unknown area) and a messy calendar."""
    write_snapshot(
        tmp_path / "raw",
        listings=[
            listing_row(1, price="$1,234.00"),
            listing_row(2, price=""),
            listing_row(3, latitude="999", description="SECRET-TEXT-NOT-FOR-LOGS"),
            listing_row(4, neighbourhood_cleansed="Atlantis"),  # not in neighbourhoods.csv
        ],
        calendar=[
            calendar_row(1, "2026-09-20"),  # first day of the window
            calendar_row(1, "2026-09-21", "f"),
            calendar_row(1, "2026-12-18"),  # day 89: last day inside the window
            calendar_row(1, "2026-12-19"),  # day 90: outside
            calendar_row(1, "2027-06-01"),  # outside
            calendar_row(2, "2026-09-25"),
            calendar_row(3, "2026-09-25"),  # listing 3 was rejected
            calendar_row(99, "2026-09-25"),  # listing 99 is not in the listings file
            calendar_row(1, "2026-09-21", "f"),  # exact duplicate key
            calendar_row(2, "not-a-date"),  # malformed
        ],
    )
    return tmp_path / "raw"


@pytest.fixture
def run_ingest():
    """Factory: load one snapshot with the service, inside `Database()` like the CLI does."""

    async def make(source: Path, rejected: Path, **kwargs):
        """Returns the TableStats of the three tables."""
        request = IngestRequest(
            data_dir=source,
            rejected_dir=rejected,
            max_reject_rate=kwargs.pop("max_reject_rate", 0.5),
        )
        async with Database():
            report = await IngestService().load_snapshot(request, kwargs.pop("snapshot", SNAPSHOT))
        return report.tables

    return make


@pytest.fixture
def reject_lines():
    """Factory: the parsed lines of one table's reject log."""

    def make(rejected: Path, table: str) -> list[dict]:
        path = rejected / SNAPSHOT.isoformat() / f"{table}.jsonl"
        return [json.loads(line) for line in path.read_text().splitlines()]

    return make
