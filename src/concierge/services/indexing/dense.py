"""Dense embeddings through the Postgres cache: only texts never embedded before reach the API.

Every batch is committed to the cache right after the API returns, so a crash later in the
run never throws away embeddings that were already paid for.
"""

import hashlib
import itertools
from collections.abc import Callable, Sequence

import numpy as np
from langchain_core.embeddings import Embeddings
from pydantic import BaseModel

from concierge.db.uow import UnitOfWork

from .errors import IndexingError

# OpenAI allows 2048 inputs and 300k tokens per request; stay below both.
# https://developers.openai.com/api/reference/resources/embeddings/methods/create
MAX_INPUTS_PER_REQUEST = 1000
MAX_TOKENS_PER_REQUEST = 250_000


class EmbedStats(BaseModel):
    cache_hits: int = 0  # a text repeated within one call counts as a hit after its first use
    new_embeddings: int = 0
    tokens: int = 0


class DenseEmbedder:
    def __init__(
        self,
        embeddings: Callable[[], Embeddings],
        *,
        model: str,
        dim: int,
        count_tokens: Callable[[str], int],
    ) -> None:
        self._embeddings_factory = embeddings
        self._embeddings: Embeddings | None = None  # built on the first cache miss
        self._model = model
        self._dim = dim
        self._count_tokens = count_tokens

    def cache_key(self, text: str) -> str:
        return hashlib.sha256(f"{self._model}\0{self._dim}\0{text}".encode()).hexdigest()

    async def estimate(self, texts: Sequence[str]) -> EmbedStats:
        """What `embed` would do, without calling the model."""
        keys = {self.cache_key(t): t for t in texts}
        async with UnitOfWork() as uow:
            cached = await uow.embedding_cache.existing_keys(keys)
        misses = [text for key, text in keys.items() if key not in cached]
        return EmbedStats(
            cache_hits=len(texts) - len(misses),
            new_embeddings=len(misses),
            tokens=sum(self._count_tokens(t) for t in misses),
        )

    async def embed(self, texts: Sequence[str]) -> tuple[list[list[float]], EmbedStats]:
        keys = [self.cache_key(t) for t in texts]
        async with UnitOfWork() as uow:
            stored = await uow.embedding_cache.vectors(set(keys))
        vectors = {key: np.frombuffer(raw, dtype="<f4") for key, raw in stored.items()}

        misses = {key: text for key, text in zip(keys, texts, strict=True) if key not in vectors}
        stats = EmbedStats(cache_hits=len(texts) - len(misses))
        for batch in self._requests(list(misses.items())):
            fresh = await self._call_model([text for _, text in batch])
            rows = [
                {
                    "key": key,
                    "model": self._model,
                    "dim": self._dim,
                    "vector": vector.astype("<f4").tobytes(),
                }
                for (key, _), vector in zip(batch, fresh, strict=True)
            ]
            async with UnitOfWork() as uow:
                await uow.embedding_cache.insert_missing(rows)
            vectors.update((key, vector) for (key, _), vector in zip(batch, fresh, strict=True))
            stats.new_embeddings += len(batch)
            stats.tokens += sum(self._count_tokens(text) for _, text in batch)

        return [vectors[key].tolist() for key in keys], stats

    def _requests(self, items: list[tuple[str, str]]) -> list[list[tuple[str, str]]]:
        batches: list[list[tuple[str, str]]] = []
        for group in itertools.batched(items, MAX_INPUTS_PER_REQUEST):
            batch: list[tuple[str, str]] = []
            tokens = 0
            for item in group:
                size = self._count_tokens(item[1])
                if batch and tokens + size > MAX_TOKENS_PER_REQUEST:
                    batches.append(batch)
                    batch, tokens = [], 0
                batch.append(item)
                tokens += size
            batches.append(batch)
        return batches

    async def _call_model(self, texts: list[str]) -> list[np.ndarray]:
        if self._embeddings is None:
            self._embeddings = self._embeddings_factory()
        result = await self._embeddings.aembed_documents(texts)
        vectors = [np.asarray(v, dtype=np.float32) for v in result]
        if len(vectors) != len(texts) or any(v.shape != (self._dim,) for v in vectors):
            raise IndexingError(
                f"The embedding model returned vectors of the wrong size (expected {self._dim})."
            )
        return vectors
