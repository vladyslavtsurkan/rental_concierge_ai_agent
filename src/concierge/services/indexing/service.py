"""Indexing use case: listings and reviews from Postgres into Qdrant.

Safe to run again: unchanged points are skipped, a changed payload is rewritten in place, and
only new or changed texts are embedded (and then only when the cache does not have them).
"""

import asyncio
import itertools
from collections.abc import Callable, Sequence
from datetime import date
from typing import Any, Protocol

from langchain_core.embeddings import Embeddings

from concierge.db.uow import UnitOfWork
from concierge.pricing import estimate_embedding_cost_usd
from concierge.schemas import IndexReport, IndexRequest, IndexTarget, TargetReport
from concierge.settings import EmbeddingConfig, ModelConfig, get_settings
from concierge.vectorstore import (
    Point,
    PointRepository,
    SparseVector,
    VectorStore,
)

from .chunks import CHUNKER_VERSION, Chunk, Chunker
from .dense import DenseEmbedder
from .errors import IndexingError
from .sparse import Bm25Encoder
from .sync import plan_sync, stored_payload

LANGUAGE = "en"


class SparseEncoder(Protocol):
    def encode(self, texts: Sequence[str]) -> list[SparseVector]: ...


def _openai_embeddings() -> Embeddings:
    from langchain_openai import OpenAIEmbeddings

    config: EmbeddingConfig = get_settings(EmbeddingConfig)
    return OpenAIEmbeddings(
        model=config.model,
        dimensions=config.dim,
        api_key=get_settings(ModelConfig).api_key,
        chunk_size=2048,  # our batches are already sized: one call, one request
        max_retries=6,  # rate limits on a long run are expected; the client backs off
    )


class IndexService:
    def __init__(
        self,
        *,
        embeddings: Callable[[], Embeddings] = _openai_embeddings,
        sparse: SparseEncoder | None = None,
        vector_store: VectorStore | None = None,
        batch_size: int = 1000,
    ) -> None:
        self._embeddings = embeddings
        self._sparse = sparse or Bm25Encoder()
        self._vector_store = vector_store
        self._batch_size = batch_size

    async def run(
        self, request: IndexRequest, on_done: Callable[[TargetReport], None] | None = None
    ) -> IndexReport:
        config: EmbeddingConfig = get_settings(EmbeddingConfig)
        chunker = Chunker()
        dense = DenseEmbedder(
            self._embeddings, model=config.model, dim=config.dim, count_tokens=chunker.count_tokens
        )
        listings, reviews = await self._read(request)
        current = self._current_listings(listings, request.limit)
        async with self._vector_store or VectorStore() as store:
            work: list[tuple[PointRepository, list[Chunk], int]] = []

            if request.target in (IndexTarget.LISTINGS, IndexTarget.ALL):
                per_listing = [chunker.listing_chunks(listing) for listing in current]
                chunks = [chunk for found in per_listing for chunk in found]
                work.append((store.listings, chunks, sum(1 for found in per_listing if not found)))

            if request.target in (IndexTarget.REVIEWS, IndexTarget.ALL):
                only = {listing["id"] for listing in current} if request.limit else None
                latest = current[0]["snapshot_date"]
                chunks, skipped = self._review_chunks(chunker, listings, reviews, latest, only)
                work.append((store.reviews, chunks, skipped))

            reports = []
            for repository, chunks, skipped in work:
                report = await self._sync(repository, chunks, dense, request)
                report.skipped_rows = skipped
                reports.append(report)
                if on_done:
                    on_done(report)
        return IndexReport(targets=reports)

    async def _read(
        self, request: IndexRequest
    ) -> tuple[list[dict[str, Any]], list[dict[str, Any]]]:
        async with UnitOfWork() as uow:
            listings = await uow.listings.newest_versions()
            reviews = []
            if request.target in (IndexTarget.REVIEWS, IndexTarget.ALL):
                reviews = await uow.reviews.texts(LANGUAGE)
        if not listings:
            raise IndexingError("There are no listings in Postgres: run `concierge ingest` first.")
        return listings, reviews

    @staticmethod
    def _current_listings(
        listings: list[dict[str, Any]], limit: int | None
    ) -> list[dict[str, Any]]:
        latest = max(listing["snapshot_date"] for listing in listings)
        current = [listing for listing in listings if listing["snapshot_date"] == latest]
        return current[:limit] if limit else current

    @staticmethod
    def _review_chunks(
        chunker: Chunker,
        listings: list[dict[str, Any]],
        reviews: list[dict[str, Any]],
        latest: date,
        only: set[int] | None,
    ) -> tuple[list[Chunk], int]:
        """Review chunks with listing fields from the newest snapshot that has the listing."""
        by_id = {listing["id"]: listing for listing in listings}
        chunks: list[Chunk] = []
        skipped = 0
        for review in reviews:
            if only is not None and review["listing_id"] not in only:
                continue
            listing = by_id.get(review["listing_id"])
            found = (
                chunker.review_chunks(
                    review, listing, in_latest_snapshot=listing["snapshot_date"] == latest
                )
                if listing
                else []
            )
            skipped += not found
            chunks.extend(found)
        return chunks, skipped

    async def _sync(
        self,
        repository: PointRepository,
        chunks: list[Chunk],
        dense: DenseEmbedder,
        request: IndexRequest,
    ) -> TargetReport:
        config = get_settings(EmbeddingConfig)
        common = {
            "embedding_model": config.model,
            "embedding_dim": config.dim,
            "chunker_version": CHUNKER_VERSION,
        }
        model = repository.spec.payload_model
        exists = await repository.exists()
        existing = await repository.payloads() if exists else {}
        plan = plan_sync(chunks, existing, common, model)
        report = TargetReport(
            collection=repository.name,
            dry_run=request.dry_run,
            chunks=len(chunks),
            unchanged=plan.unchanged,
        )
        stale = plan.to_delete if request.limit is None else []
        report.deletes_skipped = len(plan.to_delete) - len(stale)

        if request.dry_run:
            stats = await dense.estimate([c.text for c in plan.to_embed])
            report.cache_hits = stats.cache_hits
            report.new_embeddings = stats.new_embeddings
            report.tokens = stats.tokens
            report.upserted = len(plan.to_embed)
            report.payload_updated = len(plan.payload_only)
            report.deleted = len(stale)
            report.cost_usd = estimate_embedding_cost_usd(config.model, stats.tokens)
            return report

        if not exists:
            await repository.create()
        else:
            await repository.ensure_strict_mode()
        for batch in itertools.batched(plan.to_embed, self._batch_size):
            vectors, stats = await dense.embed([c.text for c in batch])
            sparse = await asyncio.to_thread(self._sparse.encode, [c.text for c in batch])
            await repository.upsert(
                [
                    Point(
                        id=c.point_id,
                        payload=stored_payload(c, common, model),
                        dense=dense_vector,
                        sparse=sparse_vector,
                    )
                    for c, dense_vector, sparse_vector in zip(batch, vectors, sparse, strict=True)
                ]
            )
            report.cache_hits += stats.cache_hits
            report.new_embeddings += stats.new_embeddings
            report.tokens += stats.tokens
            report.upserted += len(batch)

        await repository.overwrite_payloads(
            [(c.point_id, stored_payload(c, common, model)) for c in plan.payload_only]
        )
        report.payload_updated = len(plan.payload_only)
        await repository.delete(stale)
        report.deleted = len(stale)
        report.cost_usd = estimate_embedding_cost_usd(config.model, report.tokens)
        return report
