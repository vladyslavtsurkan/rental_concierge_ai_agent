"""Compare the chunks we want with the points Qdrant has, and decide the cheapest action.

Only a new or changed text costs an embedding. A changed payload with the same text (a new
price, a new chunker version) is rewritten in place.
"""

from collections.abc import Mapping, Sequence
from typing import Any

from pydantic import BaseModel

from .chunks import Chunk


class SyncPlan(BaseModel):
    to_embed: list[Chunk]
    payload_only: list[Chunk]
    unchanged: int
    to_delete: list[str]


def stored_payload(
    chunk: Chunk, common: Mapping[str, Any], payload_model: type[BaseModel]
) -> dict[str, Any]:
    """The full payload of a point, as it is written to Qdrant.

    Goes through the collection's payload model: an unknown or misspelled field fails here,
    and an empty value is left out instead of stored as null.
    """
    return payload_model(
        **chunk.payload, **common, text=chunk.text, content_hash=chunk.content_hash
    ).model_dump(mode="json", exclude_none=True)


def plan_sync(
    desired: Sequence[Chunk],
    existing: Mapping[str, Mapping[str, Any]],
    common: Mapping[str, Any],
    payload_model: type[BaseModel],
) -> SyncPlan:
    """`existing` maps point id to its stored payload without `text`."""
    to_embed: list[Chunk] = []
    payload_only: list[Chunk] = []
    unchanged = 0
    for chunk in desired:
        current = existing.get(chunk.point_id)
        if current is None or current.get("content_hash") != chunk.content_hash:
            to_embed.append(chunk)
            continue
        wanted = stored_payload(chunk, common, payload_model)
        del wanted["text"]
        if dict(current) == wanted:
            unchanged += 1
        else:
            payload_only.append(chunk)

    wanted_ids = {chunk.point_id for chunk in desired}
    to_delete = [point for point in existing if point not in wanted_ids]
    return SyncPlan(
        to_embed=to_embed, payload_only=payload_only, unchanged=unchanged, to_delete=to_delete
    )
