"""Request and report of the "ingest" use case."""

from datetime import date
from pathlib import Path

from pydantic import BaseModel, ConfigDict, Field, field_validator

from concierge.sources import CITIES, DEFAULT_DATA_DIR, DEFAULT_REJECTED_DIR


class IngestRequest(BaseModel):
    """What to load. Validation lives here, so every caller (CLI, tests, a future API) gets it."""

    model_config = ConfigDict(frozen=True)

    city: str = "seattle"
    snapshots: list[date] = Field(default_factory=list)  # empty = every snapshot found on disk
    data_dir: Path = DEFAULT_DATA_DIR
    rejected_dir: Path = DEFAULT_REJECTED_DIR
    max_reject_rate: float = Field(default=0.05, ge=0, le=1)

    @field_validator("city")
    @classmethod
    def _known_city(cls, value: str) -> str:
        if value not in CITIES:
            raise ValueError(f"unknown city {value!r}. Known: {', '.join(CITIES)}")
        return value

    @field_validator("snapshots", mode="before")
    @classmethod
    def _parse_dates(cls, value: list[date | str]) -> list[date]:
        try:
            return [date.fromisoformat(v) if isinstance(v, str) else v for v in value]
        except ValueError:
            raise ValueError("must look like 2026-09-20") from None

    @field_validator("snapshots")
    @classmethod
    def _unique_and_sorted(cls, value: list[date]) -> list[date]:
        return sorted(set(value))


class TableStats(BaseModel):
    table: str
    read: int = 0
    skipped: int = 0  # not an error: calendar rows outside the 90-day window
    loaded: int = 0
    rejected: int = 0
    # Extra counters a loader wants to report (masking hits...). Counts only, never data.
    details: dict[str, int] = Field(default_factory=dict)

    @property
    def reject_rate(self) -> float:
        considered = self.read - self.skipped
        return self.rejected / considered if considered else 0.0


class SnapshotReport(BaseModel):
    snapshot: date
    tables: list[TableStats]


class IngestReport(BaseModel):
    city: str
    snapshots: list[SnapshotReport]
