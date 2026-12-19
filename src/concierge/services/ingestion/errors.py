"""Errors of the ingestion use case."""


class IngestError(RuntimeError):
    """A load failed for a reason the user can act on (missing file, too many bad rows)."""
