"""Reading the source CSV files."""

import csv
import gzip
import re
from collections.abc import Callable, Iterator
from pathlib import Path
from typing import IO

ISO_DATE = re.compile(r"\d{4}-\d{2}-\d{2}")


def open_csv(path: Path) -> Iterator[dict[str, str]]:
    # Some listing descriptions are longer than csv's default 128 KiB field limit.
    csv.field_size_limit(10_000_000)
    opener: Callable[..., IO[str]] = gzip.open if path.suffix == ".gz" else open  # type: ignore[assignment]
    with opener(path, "rt", encoding="utf-8", newline="") as handle:
        yield from csv.DictReader(handle)
