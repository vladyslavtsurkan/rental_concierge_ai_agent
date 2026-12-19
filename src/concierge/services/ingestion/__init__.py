"""Ingestion use case: Inside Airbnb CSV snapshots into Postgres.

Public API: `IngestService` and `IngestError`. Everything else in this package (loaders, row
models, parsing, the reject log) is internal.
"""

from .errors import IngestError
from .service import IngestService

__all__ = ["IngestError", "IngestService"]
