"""Turn Postgres rows into chunks: embedded text, a stable point id and the payload.

The header put in front of every chunk holds only fields that rarely change. Anything in the
header is part of the content hash, so a volatile field there (price, counts, scores) would
force a new embedding of every chunk on every snapshot. Volatile fields live in the payload.
"""

import hashlib
import uuid
from collections.abc import Iterable, Mapping
from datetime import date
from decimal import Decimal
from functools import cached_property
from typing import Any

import tiktoken
from langchain_text_splitters import RecursiveCharacterTextSplitter
from pydantic import BaseModel, ConfigDict

CHUNKER_VERSION = 1  # bump when the chunk text or the split rules change
ENCODING = "cl100k_base"  # tokenizer of text-embedding-3-*
CHUNK_TOKENS = 300  # body only; the header is added after the split
CHUNK_OVERLAP = 50
# About 11 cm. The server normalizes geo values, so a longer value would never compare equal to
# what it returns and would look changed on every run.
COORDINATE_DIGITS = 6
POINT_NAMESPACE = uuid.UUID("6f1c2b4e-9a57-4d1e-8f43-2f6f0c1d7a90")


class Chunk(BaseModel):
    model_config = ConfigDict(frozen=True)

    point_id: str
    text: str
    payload: dict[str, Any]

    @cached_property
    def content_hash(self) -> str:
        return hashlib.sha256(self.text.encode()).hexdigest()


def point_id(key: str) -> str:
    """Same key, same id on every run: a re-run overwrites a point instead of adding one."""
    return str(uuid.uuid5(POINT_NAMESPACE, key))


def _number(value: Decimal | float | None) -> float | None:
    return None if value is None else float(value)


def _without_none(fields: Mapping[str, Any]) -> dict[str, Any]:
    # absent, not null: a range filter must never match a missing value
    return {key: value for key, value in fields.items() if value is not None}


def _unique(items: Iterable[str]) -> list[str]:
    return list(dict.fromkeys(item.strip() for item in items if item and item.strip()))


def listing_filter_fields(listing: Mapping[str, Any]) -> dict[str, Any]:
    """Listing fields a search may filter on; reviews carry a copy of them."""
    return _without_none(
        {
            "neighbourhood": listing["neighbourhood"],
            "neighbourhood_group": listing["neighbourhood_group"],
            "room_type": listing["room_type"],
            "price": _number(listing["price"]),
            "accommodates": listing["accommodates"],
            "location": {
                "lat": round(listing["latitude"], COORDINATE_DIGITS),
                "lon": round(listing["longitude"], COORDINATE_DIGITS),
            },
        }
    )


def _date_time(day: date) -> str:
    return f"{day.isoformat()}T00:00:00Z"


class Chunker:
    def __init__(self) -> None:
        self._encoding = tiktoken.get_encoding(ENCODING)
        self._splitter = RecursiveCharacterTextSplitter.from_tiktoken_encoder(
            encoding_name=ENCODING, chunk_size=CHUNK_TOKENS, chunk_overlap=CHUNK_OVERLAP
        )

    def count_tokens(self, text: str) -> int:
        return len(self._encoding.encode(text, disallowed_special=()))

    def split(self, body: str) -> list[str]:
        return [part for part in self._splitter.split_text(body) if part.strip()]

    def listing_chunks(self, listing: Mapping[str, Any]) -> list[Chunk]:
        header = (
            f"{listing['property_type']} in {listing['neighbourhood']}, "
            f"{listing['neighbourhood_group']}"
        )
        amenities = _unique(listing["amenities"] or [])
        payload = {
            "listing_id": listing["id"],
            "snapshot_date": listing["snapshot_date"].isoformat(),
            **listing_filter_fields(listing),
            **_without_none(
                {
                    "property_type": listing["property_type"],
                    "bedrooms": listing["bedrooms"],
                    "review_scores_rating": _number(listing["review_scores_rating"]),
                }
            ),
            "amenities": _unique(a.lower() for a in amenities),
        }
        bodies: dict[str, str] = {}
        if listing["description"]:
            bodies["description"] = f"{listing['name']}\n{listing['description']}"
        if amenities:
            bodies["amenities"] = "Amenities: " + ", ".join(amenities)

        return [
            Chunk(
                point_id=point_id(f"listing:{listing['id']}:{kind}:{number}"),
                text=f"{header}\n{part}",
                payload={**payload, "chunk_kind": kind},
            )
            for kind, body in bodies.items()
            for number, part in enumerate(self.split(body))
        ]

    def review_chunks(
        self, review: Mapping[str, Any], listing: Mapping[str, Any], *, in_latest_snapshot: bool
    ) -> list[Chunk]:
        header = (
            f"Guest review. {listing['room_type']} in {listing['neighbourhood']}, "
            f"{listing['neighbourhood_group']}"
        )
        payload = {
            "review_id": review["id"],
            "listing_id": review["listing_id"],
            "date": _date_time(review["date"]),
            "in_latest_snapshot": in_latest_snapshot,
            "snapshot_date": listing["snapshot_date"].isoformat(),
            **listing_filter_fields(listing),
        }
        return [
            Chunk(
                point_id=point_id(f"review:{review['listing_id']}:{review['id']}:{number}"),
                text=f"{header}\n{part}",
                payload=payload,
            )
            for number, part in enumerate(self.split(review["comment_masked"]))
        ]
