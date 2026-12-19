"""Pure cleaning functions for values that pydantic can't parse by itself.

pydantic already handles `t`/`f` booleans, ISO dates and ints like "2" or "1.0".
What it can't do: Inside Airbnb prices ("$1,234.00") and the amenities JSON string.
"""

import json
import re
from decimal import Decimal
from typing import Any

# "$99.99", "$9,999.99", "$99,999.99", "1234". Thousands commas must be well-formed.
_PRICE = re.compile(r"^\$?(\d{1,3}(?:,\d{3})+|\d+)(\.\d+)?$")


def parse_price(raw: Any) -> Decimal | None:
    """`"$1,234.00"` -> Decimal("1234.00"). Empty -> None (never 0). Garbage -> ValueError.

    Decimal, not float: money must not carry binary rounding errors.
    """
    if raw is None:
        return None
    text = str(raw).strip()
    if not text:
        return None
    match = _PRICE.match(text)
    if match is None:
        raise ValueError("unrecognised price format")
    return Decimal(text.removeprefix("$").replace(",", ""))


def parse_amenities(raw: Any) -> list[Any]:
    """The source stores a JSON list as text. Empty -> []. Not a list -> ValueError."""
    if raw is None or (isinstance(raw, str) and not raw.strip()):
        return []
    if isinstance(raw, list):
        return raw
    try:
        value = json.loads(raw)
    except (TypeError, json.JSONDecodeError):
        raise ValueError("amenities is not valid JSON") from None
    if not isinstance(value, list):
        raise ValueError("amenities is not a JSON list")
    return value
