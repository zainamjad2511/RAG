from dataclasses import replace

from sentence_transformers import CrossEncoder

from app.providers.reranker.base import Reranker
from app.providers.vectorstore.base import RetrievedChunk


class BGEReranker(Reranker):
    """Cross-encoder reranker using BAAI/bge-reranker-base."""

    def __init__(self, model_name: str = "BAAI/bge-reranker-base") -> None:
        self._model = CrossEncoder(model_name)

    def rerank(self, query: str, chunks: list[RetrievedChunk]) -> list[RetrievedChunk]:
        if not chunks:
            return []

        pairs = [(query, chunk.text) for chunk in chunks]
        scores = self._model.predict(pairs)

        rescored = [replace(chunk, score=float(score)) for chunk, score in zip(chunks, scores)]
        return sorted(rescored, key=lambda c: c.score, reverse=True)
