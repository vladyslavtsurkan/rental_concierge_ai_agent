from typing import Any

from pydantic import BaseModel, ConfigDict


class SparseVector(BaseModel):
    """Term ids with their weights. Both lists have the same length."""

    model_config = ConfigDict(frozen=True)

    indices: list[int]
    values: list[float]


class Point(BaseModel):
    """One point to store: a stable id, the payload and both vectors."""

    id: str
    payload: dict[str, Any]
    dense: list[float]
    sparse: SparseVector
