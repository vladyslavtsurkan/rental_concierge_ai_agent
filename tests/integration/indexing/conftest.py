"""Indexing against the compose Qdrant and the test Postgres, with fake embedders.

Collections get a `test_` prefix and are dropped around each test; the dev collections are
never touched. Skipped when Qdrant is not running.
"""

import hashlib
from collections.abc import AsyncIterator
from datetime import date
from decimal import Decimal

import pytest
from langchain_core.embeddings import DeterministicFakeEmbedding, Embeddings
from qdrant_client import AsyncQdrantClient

from concierge.bootstrap import Database
from concierge.db.uow import UnitOfWork
from concierge.schemas import IndexReport, IndexRequest
from concierge.services.indexing import IndexService
from concierge.vectorstore import SparseVector, VectorStore

PREFIX = "test_"
DIM = 16
LATEST = date(2026, 9, 20)
OLDER = date(2026, 6, 15)


class CountingEmbeddings(Embeddings):
    """Deterministic vectors; records every text sent to the "API"."""

    def __init__(self) -> None:
        self.sent: list[str] = []
        self._fake = DeterministicFakeEmbedding(size=DIM)

    def embed_documents(self, texts: list[str]) -> list[list[float]]:
        self.sent.extend(texts)
        return self._fake.embed_documents(texts)

    def embed_query(self, text: str) -> list[float]:
        return self._fake.embed_query(text)


class FakeSparse:
    def encode(self, texts):
        vectors = []
        for text in texts:
            ids = sorted({int(hashlib.md5(w.encode()).hexdigest()[:6], 16) for w in text.split()})  # noqa: S324
            vectors.append(SparseVector(indices=ids, values=[1.0] * len(ids)))
        return vectors


@pytest.fixture
async def qdrant() -> AsyncIterator[AsyncQdrantClient]:
    client = AsyncQdrantClient(url="http://localhost:6333", timeout=5)
    try:
        await client.get_collections()
    except Exception:
        await client.close()
        pytest.skip("Qdrant is not reachable (docker compose up -d)")

    async def drop() -> None:
        for collection in (await client.get_collections()).collections:
            if collection.name.startswith(PREFIX):
                await client.delete_collection(collection.name)

    await drop()
    yield client
    await drop()
    await client.close()


@pytest.fixture
def embeddings() -> CountingEmbeddings:
    return CountingEmbeddings()


@pytest.fixture
def index(clean_db, qdrant, embeddings, monkeypatch):
    """Run the service inside `Database()`, like the CLI does."""
    monkeypatch.setenv("EMBEDDING_DIM", str(DIM))

    async def run(request: IndexRequest | None = None) -> IndexReport:
        service = IndexService(
            embeddings=lambda: embeddings,
            sparse=FakeSparse(),
            vector_store=VectorStore(client=qdrant, prefix=PREFIX),
            batch_size=3,  # several batches even with tiny data
        )
        async with Database():
            return await service.run(request or IndexRequest())

    return run


def listing_row(listing_id: int, snapshot: date = LATEST, **changes) -> dict:
    row = {
        "snapshot_date": snapshot,
        "id": listing_id,
        "name": f"Listing {listing_id}",
        "listing_url": "https://example.test",
        "property_type": "Entire home",
        "room_type": "Entire home/apt",
        "accommodates": 2,
        "amenities": ["Wifi", "Kitchen"],
        "neighbourhood": "Fremont",
        "latitude": 47.6,
        "longitude": -122.3,
        "description": f"Description of listing {listing_id}.",
        "price": Decimal("100"),
        "bedrooms": 1, "beds": None, "bathrooms_text": None,
        "minimum_nights": None, "maximum_nights": None,
        "has_availability": None, "availability_30": None, "availability_60": None,
        "availability_90": None, "availability_365": None, "number_of_reviews": None,
        "number_of_reviews_ltm": None, "first_review": None, "last_review": None,
        "review_scores_rating": None, "review_scores_accuracy": None,
        "review_scores_cleanliness": None, "review_scores_checkin": None,
        "review_scores_communication": None, "review_scores_location": None,
        "review_scores_value": None, "host_is_superhost": None, "host_listings_count": None,
    }  # fmt: skip
    return row | changes


def review_row(listing_id: int, review_id: int, text: str, language: str = "en") -> dict:
    return {
        "listing_id": listing_id,
        "id": review_id,
        "date": date(2026, 5, 1),
        "comment_masked": text,
        "language": language,
        "first_seen_snapshot": OLDER,
    }


@pytest.fixture
async def seeded(session_factory):
    """Listings 1-3 in the latest snapshot, listing 4 only in the older one; 5 reviews."""
    async with UnitOfWork(session_factory) as uow:
        for day in (OLDER, LATEST):
            await uow.snapshots.mark_started(day, city="Seattle", source_base_url="u", license="l")
        await uow.neighbourhoods.create(
            {"neighbourhood": "Fremont", "neighbourhood_group": "Other"}
        )
        await uow.listings.upsert_many(
            [listing_row(i, OLDER) for i in (1, 2, 4)] + [listing_row(i) for i in (1, 2, 3)]
        )
        await uow.reviews.upsert_many(
            [
                review_row(1, 10, "Great host, quiet place."),
                review_row(1, 11, "Close to the park."),
                review_row(2, 20, "Spotless kitchen."),
                review_row(4, 40, "Old listing, still a good stay."),
                review_row(3, 30, "Très bien.", language="fr"),
            ]
        )
