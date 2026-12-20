"""The Qdrant connection: one client, and the repositories that use it.

    async with VectorStore() as store:
        await store.listings.upsert(points)

Like `Database` for Postgres: it opens the client on enter and closes it on exit. A client
passed in by the caller (tests) is used as it is and never closed here.
"""

from types import TracebackType
from typing import Self

from qdrant_client import AsyncQdrantClient

from concierge.settings import EmbeddingConfig, QdrantConfig, get_settings

from .repositories import ListingPoints, ReviewPoints

# A write waits until the points are stored while the server also builds its index, so a slow
# request is normal on a long run. The client default is 5 s.
QDRANT_TIMEOUT = 120


class VectorStore:
    def __init__(
        self,
        *,
        client: AsyncQdrantClient | None = None,
        prefix: str = "",
        timeout: int = QDRANT_TIMEOUT,
    ) -> None:
        self._given_client = client
        self._prefix = prefix  # names collections apart in tests
        self._timeout = timeout
        self._client: AsyncQdrantClient | None = None
        self._listings: ListingPoints | None = None
        self._reviews: ReviewPoints | None = None

    async def __aenter__(self) -> Self:
        if self._client is not None:
            raise RuntimeError("VectorStore is already open; create one per block")
        qdrant = get_settings(QdrantConfig)
        embedding = get_settings(EmbeddingConfig)
        self._client = self._given_client or AsyncQdrantClient(
            url=qdrant.url, timeout=self._timeout
        )
        shared = {
            "prefix": self._prefix,
            "model": embedding.model,
            "dim": embedding.dim,
            "url": qdrant.url,
            "timeout": self._timeout,
        }
        self._listings = ListingPoints(self._client, **shared)
        self._reviews = ReviewPoints(self._client, **shared)
        return self

    async def __aexit__(
        self,
        exc_type: type[BaseException] | None,
        exc: BaseException | None,
        tb: TracebackType | None,
    ) -> None:
        client, self._client, self._listings, self._reviews = self._client, None, None, None
        if client is not None and self._given_client is None:
            await client.close()

    @property
    def listings(self) -> ListingPoints:
        if self._listings is None:
            raise RuntimeError("VectorStore must be used inside 'async with'")
        return self._listings

    @property
    def reviews(self) -> ReviewPoints:
        if self._reviews is None:
            raise RuntimeError("VectorStore must be used inside 'async with'")
        return self._reviews
