"""BM25 term weights, computed locally with FastEmbed. Free: no API call.

Documents carry term frequencies only; the collection's IDF modifier makes Qdrant weight each
term by how rare it is across the whole collection. Queries must use `query_embed`, not `embed`.
"""

from collections.abc import Sequence

from concierge.vectorstore import SparseVector

BM25_MODEL = "Qdrant/bm25"


class Bm25Encoder:
    def __init__(self) -> None:
        self._model = None  # loading takes a moment and may download the model files once

    def encode(self, texts: Sequence[str]) -> list[SparseVector]:
        if self._model is None:
            from fastembed import SparseTextEmbedding

            self._model = SparseTextEmbedding(BM25_MODEL)
        return [
            SparseVector(indices=e.indices.tolist(), values=e.values.tolist())
            for e in self._model.embed(list(texts))
        ]
