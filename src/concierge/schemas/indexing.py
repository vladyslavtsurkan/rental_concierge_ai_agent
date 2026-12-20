from enum import StrEnum

from pydantic import BaseModel, Field


class IndexTarget(StrEnum):
    LISTINGS = "listings"
    REVIEWS = "reviews"
    ALL = "all"


class IndexRequest(BaseModel):
    target: IndexTarget = IndexTarget.ALL
    limit: int | None = Field(
        default=None, ge=1, description="First N listings of the latest snapshot and their reviews."
    )
    dry_run: bool = False


class TargetReport(BaseModel):
    """Counts for one collection. Never holds texts."""

    collection: str
    dry_run: bool
    chunks: int = 0
    unchanged: int = 0
    cache_hits: int = 0
    new_embeddings: int = 0
    tokens: int = 0
    cost_usd: float | None = 0.0
    upserted: int = 0
    payload_updated: int = 0
    deleted: int = 0
    deletes_skipped: int = Field(
        default=0, description="Stale points left in place because the run was limited."
    )
    skipped_rows: int = Field(default=0, description="Source rows with nothing to index.")


class IndexReport(BaseModel):
    targets: list[TargetReport]
