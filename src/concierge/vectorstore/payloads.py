"""Payload models: the one place that names the fields stored next to each vector.

A filter on a field that does not exist matches nothing and raises no error, so a misspelled
name looks like "no results". Writing through these models refuses unknown fields, and the
indexes in `collections.py` are checked against them.
"""

import datetime as dt
from typing import Literal

from pydantic import BaseModel, ConfigDict


class GeoPoint(BaseModel):
    lat: float
    lon: float


class _Payload(BaseModel):
    # absent fields are left out when dumping: a range filter must never match a missing value
    model_config = ConfigDict(extra="forbid")

    text: str
    content_hash: str
    embedding_model: str
    embedding_dim: int
    chunker_version: int
    snapshot_date: dt.date


class _ListingFields(_Payload):
    """Listing fields a search may filter on; review points carry a copy of them."""

    listing_id: int
    neighbourhood: str
    neighbourhood_group: str
    room_type: str
    price: float | None = None
    accommodates: int
    location: GeoPoint


class ListingPayload(_ListingFields):
    chunk_kind: Literal["description", "amenities"]
    property_type: str
    bedrooms: int | None = None
    review_scores_rating: float | None = None
    amenities: list[str]


class ReviewPayload(_ListingFields):
    review_id: int
    date: dt.datetime
    in_latest_snapshot: bool
