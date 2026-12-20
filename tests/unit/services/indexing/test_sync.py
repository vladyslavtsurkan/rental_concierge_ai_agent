from pydantic import BaseModel, ConfigDict

from concierge.services.indexing.chunks import Chunk
from concierge.services.indexing.sync import plan_sync, stored_payload

COMMON = {"embedding_model": "m", "embedding_dim": 8, "chunker_version": 1}


class Payload(BaseModel):
    """A small stand-in for a collection's payload model."""

    model_config = ConfigDict(extra="forbid")

    listing_id: int
    price: float | None = None
    text: str
    content_hash: str
    embedding_model: str
    embedding_dim: int
    chunker_version: int


def chunk(point: str, text: str = "t", **payload) -> Chunk:
    return Chunk(point_id=point, text=text, payload={"listing_id": 1, **payload})


def stored(c: Chunk) -> dict:
    payload = stored_payload(c, COMMON, Payload)
    del payload["text"]
    return payload


def plan(desired, existing):
    return plan_sync(desired, existing, COMMON, Payload)


def test_new_point_is_embedded():
    result = plan([chunk("a")], {})
    assert [c.point_id for c in result.to_embed] == ["a"]
    assert result.payload_only == [] and result.unchanged == 0 and result.to_delete == []


def test_same_text_and_payload_is_unchanged():
    result = plan([chunk("a")], {"a": stored(chunk("a"))})
    assert result.to_embed == [] and result.payload_only == [] and result.unchanged == 1


def test_new_price_is_a_payload_update_not_an_embedding():
    result = plan([chunk("a", price=99.0)], {"a": stored(chunk("a", price=120.0))})
    assert result.to_embed == [] and [c.point_id for c in result.payload_only] == ["a"]


def test_removed_field_is_a_payload_update():
    result = plan([chunk("a")], {"a": stored(chunk("a", price=120.0))})
    assert [c.point_id for c in result.payload_only] == ["a"]


def test_new_chunker_version_with_same_text_is_a_payload_update():
    old = stored(chunk("a")) | {"chunker_version": 0}
    result = plan([chunk("a")], {"a": old})
    assert result.to_embed == [] and len(result.payload_only) == 1


def test_changed_text_is_embedded():
    result = plan([chunk("a", "new")], {"a": stored(chunk("a", "old"))})
    assert [c.point_id for c in result.to_embed] == ["a"]


def test_points_no_longer_wanted_are_deleted():
    result = plan([chunk("a")], {"a": stored(chunk("a")), "b": stored(chunk("b"))})
    assert result.to_delete == ["b"]


def test_an_empty_price_is_not_stored():
    assert "price" not in stored(chunk("a", price=None))
