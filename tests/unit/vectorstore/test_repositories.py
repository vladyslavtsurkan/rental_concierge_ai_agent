import httpx
import pytest
from qdrant_client.http.exceptions import ResponseHandlingException

from concierge.vectorstore import (
    LISTINGS,
    REVIEWS,
    ListingPoints,
    Point,
    QdrantUnavailableError,
    ReviewPoints,
    SparseVector,
)
from concierge.vectorstore.repositories import base


class RecordingClient:
    def __init__(self) -> None:
        self.requests: list[int] = []

    async def upsert(self, name, points, wait):
        self.requests.append(len(points))


class DownClient:
    async def scroll(self, *args, **kwargs):
        raise ResponseHandlingException(httpx.ConnectError("refused"))


def repository(client, cls=ListingPoints, prefix=""):
    return cls(client, prefix=prefix, model="m", dim=2, url="http://x:6333", timeout=5)


def point(i: int) -> Point:
    return Point(
        id=str(i), payload={}, dense=[0.0, 0.0], sparse=SparseVector(indices=[1], values=[1.0])
    )


async def test_upsert_sends_bounded_requests(monkeypatch):
    """One request holds the vectors as JSON text; it must stay far below the server limit."""
    monkeypatch.setattr(base, "_UPSERT_BATCH", 3)
    client = RecordingClient()

    await repository(client).upsert([point(i) for i in range(8)])

    assert client.requests == [3, 3, 2]


def test_each_repository_names_its_own_collection():
    assert repository(None, ListingPoints).spec is LISTINGS
    assert repository(None, ReviewPoints).spec is REVIEWS
    assert repository(None, ReviewPoints, prefix="test_").name == "test_reviews"


async def test_transport_errors_become_ours():
    with pytest.raises(QdrantUnavailableError, match="not reachable at http://x:6333"):
        await repository(DownClient()).payloads()
