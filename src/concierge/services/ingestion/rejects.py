"""Rejected-rows log: one JSON line per rejected row, with a reason and the row's key only.

The raw row is never written (ADR-002 D7): it could hold PII, and the log is a plain file.
"""

import json
from collections import Counter
from collections.abc import Mapping
from pathlib import Path
from types import TracebackType
from typing import IO, Self

from pydantic import ValidationError

_MAX_VALUE_LEN = 40  # a key value comes from the file, so cap it


class RejectLog:
    """Rewritten on every run, so running ingest twice leaves the same file (idempotent).

    At most `max_lines_per_reason` lines per reason; the rest are counted in a summary line.
    One bad column can reject 100k calendar rows and we don't want a 100k-line file.
    """

    def __init__(self, path: Path, max_lines_per_reason: int = 1000) -> None:
        self.path = path
        self._max = max_lines_per_reason
        self._counts: Counter[str] = Counter()
        self._file: IO[str] | None = None

    def __enter__(self) -> Self:
        self.path.parent.mkdir(parents=True, exist_ok=True)
        self._file = self.path.open("w", encoding="utf-8")
        return self

    def __exit__(
        self,
        exc_type: type[BaseException] | None,
        exc: BaseException | None,
        tb: TracebackType | None,
    ) -> None:
        for reason, total in sorted(self._counts.items()):
            if total > self._max:
                self._write(
                    {"summary": True, "reason": reason, "total": total, "logged": self._max}
                )
        self._out.close()

    @property
    def total(self) -> int:
        return sum(self._counts.values())

    def add(self, row_number: int, reason: str, key: Mapping[str, object]) -> None:
        self._counts[reason] += 1
        if self._counts[reason] <= self._max:
            safe_key = {k: str(v)[:_MAX_VALUE_LEN] for k, v in key.items()}
            self._write({"row": row_number, "reason": reason, "key": safe_key})

    @property
    def _out(self) -> IO[str]:
        if self._file is None:
            raise RuntimeError("RejectLog must be used inside a with-block")
        return self._file

    def _write(self, record: dict[str, object]) -> None:
        self._out.write(json.dumps(record, ensure_ascii=True) + "\n")


def reject_reason(exc: ValidationError) -> str:
    """Short reason built from field names and error types only.

    Never from `exc` text or `errors()[i]["input"]`: those contain the bad value, and the
    reject log must not hold source data (ADR-002 D7).
    """
    parts = [f"{'.'.join(str(p) for p in err['loc'])}:{err['type']}" for err in exc.errors()]
    return "; ".join(parts[:3]) + (f" (+{len(parts) - 3} more)" if len(parts) > 3 else "")
