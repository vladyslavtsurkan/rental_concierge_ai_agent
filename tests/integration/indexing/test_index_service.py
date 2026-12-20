import pytest
from qdrant_client import models
from sqlalchemy import text

from concierge.db.uow import UnitOfWork
from concierge.schemas import IndexRequest, IndexTarget
from concierge.services.indexing import IndexingError
from concierge.services.indexing.chunks import CHUNKER_VERSION
from concierge.vectorstore import CollectionMismatchError

from .conftest import DIM, PREFIX, review_row


async def all_points(qdrant, name: str) -> list[models.Record]:
    records, _ = await qdrant.scroll(PREFIX + name, limit=1000, with_payload=True)
    return records


async def test_first_run_indexes_listings_and_english_reviews(seeded, index, qdrant):
    report = await index()

    listings, reviews = report.targets
    assert (listings.chunks, listings.upserted) == (6, 6)  # 3 listings x (description, amenities)
    assert (reviews.chunks, reviews.upserted) == (4, 4)  # the French review is not indexed
    assert len(await all_points(qdrant, "listings")) == 6
    by_review = {p.payload["review_id"]: p.payload for p in await all_points(qdrant, "reviews")}
    assert by_review[40]["in_latest_snapshot"] is False  # listing 4 left the latest snapshot
    assert by_review[40]["snapshot_date"] == "2026-06-15"
    assert by_review[10]["in_latest_snapshot"] is True


async def test_payload_indexes_exist_before_any_point(seeded, index, qdrant, monkeypatch):
    seen = {}
    original = qdrant.upsert

    async def spy(name, points, **kwargs):
        if name not in seen:
            seen[name] = (await qdrant.get_collection(name)).payload_schema.keys()
        return await original(name, points, **kwargs)

    monkeypatch.setattr(qdrant, "upsert", spy)
    await index()

    assert {"price", "neighbourhood", "location", "amenities"} <= seen[PREFIX + "listings"]
    assert {"price", "date", "in_latest_snapshot", "listing_id"} <= seen[PREFIX + "reviews"]


async def test_every_point_has_the_common_payload(seeded, index, qdrant):
    await index()
    for name in ("listings", "reviews"):
        for point in await all_points(qdrant, name):
            assert point.payload["embedding_model"] == "text-embedding-3-small"
            assert point.payload["embedding_dim"] == DIM
            assert point.payload["chunker_version"] == CHUNKER_VERSION
            assert len(point.payload["content_hash"]) == 64 and point.payload["text"]


async def test_second_run_changes_nothing_and_calls_no_model(seeded, index, embeddings):
    await index()
    embeddings.sent.clear()

    report = await index()

    assert embeddings.sent == []
    for target in report.targets:
        assert (target.upserted, target.payload_updated, target.deleted) == (0, 0, 0)
        assert target.unchanged == target.chunks


async def test_changed_review_text_costs_one_embedding(session_factory, seeded, index, embeddings):
    await index()
    embeddings.sent.clear()
    async with UnitOfWork(session_factory) as uow:
        await uow.reviews.upsert_many([review_row(1, 10, "Noisy at night.")])

    report = await index(IndexRequest(target=IndexTarget.REVIEWS))

    assert len(embeddings.sent) == 1 and embeddings.sent[0].endswith("Noisy at night.")
    assert report.targets[0].upserted == 1


async def test_new_price_updates_payloads_without_embedding(
    session_factory, seeded, index, embeddings, qdrant
):
    await index()
    embeddings.sent.clear()
    async with UnitOfWork(session_factory) as uow:
        await uow.session.execute(
            text("UPDATE listings SET price = NULL WHERE id = 1 AND snapshot_date = '2026-09-20'")
        )
        await uow.session.execute(
            text("UPDATE listings SET price = 75 WHERE id = 2 AND snapshot_date = '2026-09-20'")
        )

    listings, reviews = (await index()).targets

    assert embeddings.sent == []
    assert listings.payload_updated == 4 and reviews.payload_updated == 3
    prices = {
        (p.payload["listing_id"], p.payload["review_id"]): p.payload.get("price")
        for p in await all_points(qdrant, "reviews")
    }
    assert prices[(1, 10)] is None  # removed, not null
    assert prices[(2, 20)] == 75.0


async def test_listing_gone_from_latest_snapshot_is_deleted(session_factory, seeded, index, qdrant):
    await index()
    async with UnitOfWork(session_factory) as uow:
        await uow.session.execute(
            text("DELETE FROM listings WHERE id = 1 AND snapshot_date = '2026-09-20'")
        )

    listings, reviews = (await index()).targets

    assert listings.deleted == 2
    assert {p.payload["listing_id"] for p in await all_points(qdrant, "listings")} == {2, 3}
    kept = [p.payload for p in await all_points(qdrant, "reviews") if p.payload["listing_id"] == 1]
    assert len(kept) == 2 and not any(p["in_latest_snapshot"] for p in kept)
    assert reviews.payload_updated == 2 and reviews.deleted == 0


async def test_limited_run_never_deletes(seeded, index, qdrant):
    await index()

    listings, reviews = (await index(IndexRequest(limit=1))).targets

    assert (listings.chunks, listings.deleted, listings.deletes_skipped) == (2, 0, 4)
    assert reviews.chunks == 2  # reviews of listing 1 only
    assert len(await all_points(qdrant, "listings")) == 6


async def test_dry_run_counts_and_writes_nothing(seeded, index, embeddings, qdrant):
    listings, reviews = (await index(IndexRequest(dry_run=True))).targets

    assert embeddings.sent == []
    assert not await qdrant.collection_exists(PREFIX + "listings")
    # the three amenities chunks have the same text: embedded once, the other two are hits
    assert (listings.new_embeddings, listings.cache_hits) == (4, 2)
    assert listings.tokens > 0 and listings.cost_usd > 0
    assert reviews.upserted == 4  # "would upsert"


async def test_cache_survives_a_qdrant_reset(seeded, index, embeddings, qdrant, sql):
    await index()
    assert sql("SELECT count(*) FROM embedding_cache")[0][0] == 8  # 4 + 4 distinct texts
    await qdrant.delete_collection(PREFIX + "listings")
    embeddings.sent.clear()

    listings, _ = (await index()).targets

    assert embeddings.sent == [] and listings.cache_hits == 6 and listings.upserted == 6


async def test_collection_with_another_size_is_refused(seeded, index, qdrant, monkeypatch):
    await index(IndexRequest(target=IndexTarget.LISTINGS))
    monkeypatch.setenv("EMBEDDING_DIM", "32")
    from concierge.settings import get_settings

    get_settings.cache_clear()
    with pytest.raises(CollectionMismatchError, match="size"):
        await index(IndexRequest(target=IndexTarget.LISTINGS))
    assert len(await all_points(qdrant, "listings")) == 6


async def test_empty_postgres_is_an_error(index):
    with pytest.raises(IndexingError, match="ingest"):
        await index()


async def test_strict_mode_refuses_a_filter_on_an_unindexed_field(seeded, index, qdrant):
    await index()

    info = await qdrant.get_collection(PREFIX + "listings")
    assert info.config.strict_mode_config.enabled
    assert info.config.strict_mode_config.unindexed_filtering_retrieve is False
    with pytest.raises(Exception, match="(?i)index"):
        await qdrant.scroll(
            PREFIX + "listings",
            scroll_filter=models.Filter(
                must=[
                    models.FieldCondition(key="embedding_model", match=models.MatchValue(value="x"))
                ]
            ),
        )


async def test_strict_mode_is_added_to_an_older_collection(seeded, index, qdrant):
    await index()
    await qdrant.update_collection(
        PREFIX + "listings", strict_mode_config=models.StrictModeConfig(enabled=False)
    )

    await index()

    config = (await qdrant.get_collection(PREFIX + "listings")).config.strict_mode_config
    assert config.enabled and config.unindexed_filtering_retrieve is False
