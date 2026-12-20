"""Qdrant: collections, payload models and the write/admin repositories.

The only package that imports `qdrant_client`, the way `concierge.db` is the only one that
imports SQLAlchemy. Services work with `Point` and the repositories; retrievers add the queries.
"""

from .client import VectorStore
from .collections import DENSE, LISTINGS, REVIEWS, SPARSE, CollectionSpec
from .errors import (
    CollectionMismatchError,
    QdrantUnavailableError,
    RequestRejectedError,
    VectorStoreError,
)
from .payloads import ListingPayload, ReviewPayload
from .points import Point, SparseVector
from .repositories import ListingPoints, PointRepository, ReviewPoints

__all__ = [
    "DENSE",
    "LISTINGS",
    "REVIEWS",
    "SPARSE",
    "CollectionMismatchError",
    "CollectionSpec",
    "ListingPayload",
    "ListingPoints",
    "Point",
    "PointRepository",
    "QdrantUnavailableError",
    "RequestRejectedError",
    "ReviewPayload",
    "ReviewPoints",
    "SparseVector",
    "VectorStore",
    "VectorStoreError",
]
