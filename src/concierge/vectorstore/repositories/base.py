"""Write and admin operations for one collection. Queries belong to the retrievers, not here.

Like the Postgres repositories, a subclass only names its collection (`spec`). Qdrant has no
transactions, so there is no unit of work: callers are idempotent instead (same ids, same
payloads), and a repeated call is safe.
"""

from collections.abc import Generator, Mapping, Sequence
from contextlib import contextmanager
from typing import Any, ClassVar

import httpx
from qdrant_client import AsyncQdrantClient, models
from qdrant_client.http.exceptions import ResponseHandlingException, UnexpectedResponse

from ..collections import DENSE, SPARSE, CollectionSpec
from ..errors import CollectionMismatchError, qdrant_unavailable, request_rejected
from ..points import Point

_SCROLL_PAGE = 2000
_PAYLOAD_BATCH = 500
# A point is about 30 KB of JSON (a dense vector as text) and a request may not exceed 32 MiB:
# send far fewer points per request than that allows.
_UPSERT_BATCH = 200

# A filter on a field without a payload index is a slow full scan: refuse it instead.
STRICT_MODE = models.StrictModeConfig(enabled=True, unindexed_filtering_retrieve=False)


class PointRepository:
    spec: ClassVar[CollectionSpec]

    def __init__(
        self,
        client: AsyncQdrantClient,
        *,
        prefix: str,
        model: str,
        dim: int,
        url: str,
        timeout: float,
    ) -> None:
        self._client = client
        self._prefix = prefix
        self._model = model
        self._dim = dim
        self._url = url
        self._timeout = timeout

    @property
    def name(self) -> str:
        return self._prefix + self.spec.name

    @contextmanager
    def _transport(self) -> Generator[None]:
        """Turn the client's transport and HTTP errors into our own, with a readable message."""
        try:
            yield
        except (ResponseHandlingException, httpx.TransportError) as exc:
            raise qdrant_unavailable(exc, self._url, self._timeout) from None
        except UnexpectedResponse as exc:
            raise request_rejected(exc.status_code, exc.reason_phrase, exc.content) from None

    async def exists(self) -> bool:
        """False when missing. Raises when it exists but does not fit the settings."""
        with self._transport():
            if not await self._client.collection_exists(self.name):
                return False
            info = await self._client.get_collection(self.name)
        vectors = info.config.params.vectors
        dense = vectors.get(DENSE) if isinstance(vectors, Mapping) else None
        sparse = info.config.params.sparse_vectors or {}
        metadata = info.config.metadata or {}
        if dense is None or SPARSE not in sparse:
            raise CollectionMismatchError(
                f"Collection {self.name!r} has no {DENSE!r}/{SPARSE!r} vectors."
            )
        if dense.size != self._dim or metadata.get("embedding_model") != self._model:
            raise CollectionMismatchError(
                f"Collection {self.name!r} holds {metadata.get('embedding_model')} vectors of size "
                f"{dense.size}, but the settings ask for {self._model} of size {self._dim}. "
                "Use a new collection; nothing was written."
            )
        return True

    async def create(self) -> None:
        """Create the collection and every payload index before any point is written.

        An index added after the data is loaded needs an HNSW rebuild before filtered
        searches can use it.
        """
        with self._transport():
            await self._client.create_collection(
                self.name,
                vectors_config={
                    DENSE: models.VectorParams(size=self._dim, distance=models.Distance.COSINE)
                },
                sparse_vectors_config={
                    SPARSE: models.SparseVectorParams(modifier=models.Modifier.IDF)
                },
                strict_mode_config=STRICT_MODE,
                metadata={"embedding_model": self._model, "embedding_dim": self._dim},
            )
            for field, schema in self.spec.indexes.items():
                await self._client.create_payload_index(self.name, field, field_schema=schema)

    async def ensure_strict_mode(self) -> None:
        """Turn strict mode on for a collection created without it. Changes the config only."""
        with self._transport():
            current = (await self._client.get_collection(self.name)).config.strict_mode_config
            if current and current.enabled and current.unindexed_filtering_retrieve is False:
                return
            await self._client.update_collection(self.name, strict_mode_config=STRICT_MODE)

    async def payloads(self) -> dict[str, dict[str, Any]]:
        """Point id to payload, without the text (the content hash stands for it).

        Reads the whole collection into memory: fine for a few hundred thousand points.
        """
        found: dict[str, dict[str, Any]] = {}
        offset = None
        with self._transport():
            while True:
                records, offset = await self._client.scroll(
                    self.name,
                    limit=_SCROLL_PAGE,
                    offset=offset,
                    with_payload=models.PayloadSelectorExclude(exclude=["text"]),
                    with_vectors=False,
                )
                found.update((str(r.id), r.payload or {}) for r in records)
                if offset is None:
                    return found

    async def upsert(self, points: Sequence[Point]) -> None:
        structs = [
            models.PointStruct(
                id=p.id,
                vector={
                    DENSE: p.dense,
                    SPARSE: models.SparseVector(indices=p.sparse.indices, values=p.sparse.values),
                },
                payload=p.payload,
            )
            for p in points
        ]
        with self._transport():
            for start in range(0, len(structs), _UPSERT_BATCH):
                await self._client.upsert(
                    self.name, points=structs[start : start + _UPSERT_BATCH], wait=True
                )

    async def overwrite_payloads(self, items: Sequence[tuple[str, dict[str, Any]]]) -> None:
        """Replace whole payloads, so a field that became empty (no price) disappears."""
        with self._transport():
            for start in range(0, len(items), _PAYLOAD_BATCH):
                operations = [
                    models.OverwritePayloadOperation(
                        overwrite_payload=models.SetPayload(payload=payload, points=[point])
                    )
                    for point, payload in items[start : start + _PAYLOAD_BATCH]
                ]
                await self._client.batch_update_points(self.name, operations, wait=True)

    async def delete(self, ids: Sequence[str]) -> None:
        with self._transport():
            for start in range(0, len(ids), _PAYLOAD_BATCH):
                batch = list(ids[start : start + _PAYLOAD_BATCH])
                await self._client.delete(
                    self.name, points_selector=models.PointIdsList(points=batch), wait=True
                )
