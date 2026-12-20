"""The collections: their names, payload models and payload indexes."""

from pydantic import BaseModel, ConfigDict
from qdrant_client import models

from .payloads import ListingPayload, ReviewPayload

DENSE = "dense"
SPARSE = "sparse"

_KEYWORD = models.PayloadSchemaType.KEYWORD
_INTEGER = models.PayloadSchemaType.INTEGER
_FLOAT = models.PayloadSchemaType.FLOAT

_LISTING_FILTERS = {
    "listing_id": _INTEGER,
    "neighbourhood": _KEYWORD,
    "neighbourhood_group": _KEYWORD,
    "room_type": _KEYWORD,
    "price": _FLOAT,
    "accommodates": _INTEGER,
    "location": models.PayloadSchemaType.GEO,
}


class CollectionSpec(BaseModel):
    model_config = ConfigDict(frozen=True)

    name: str
    payload_model: type[BaseModel]
    indexes: dict[str, models.PayloadSchemaType]


LISTINGS = CollectionSpec(
    name="listings",
    payload_model=ListingPayload,
    indexes={
        **_LISTING_FILTERS,
        "chunk_kind": _KEYWORD,
        "property_type": _KEYWORD,
        "bedrooms": _INTEGER,
        "amenities": _KEYWORD,
        "review_scores_rating": _FLOAT,
    },
)
REVIEWS = CollectionSpec(
    name="reviews",
    payload_model=ReviewPayload,
    indexes={
        **_LISTING_FILTERS,
        "review_id": _INTEGER,
        "date": models.PayloadSchemaType.DATETIME,
        "in_latest_snapshot": models.PayloadSchemaType.BOOL,
    },
)
