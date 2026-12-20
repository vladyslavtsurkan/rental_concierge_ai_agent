"""Pydantic models that cross layer boundaries: what a use case receives and what it returns.

Services take and return these; the CLI (and later an API or an agent tool) builds and reads them.
Row-level models for the CSV files stay with the code that parses them
(`concierge.services.ingestion.rows`). This package must never import the database layer.
"""

from .indexing import IndexReport, IndexRequest, IndexTarget, TargetReport
from .ingest import IngestReport, IngestRequest, SnapshotReport, TableStats
from .llm_smoke import SmokeLLMResult, TokenUsage

__all__ = [
    "IndexReport",
    "IndexRequest",
    "IndexTarget",
    "IngestReport",
    "IngestRequest",
    "SmokeLLMResult",
    "SnapshotReport",
    "TableStats",
    "TargetReport",
    "TokenUsage",
]
