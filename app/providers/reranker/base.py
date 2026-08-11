from abc import ABC, abstractmethod

from app.providers.vectorstore.base import RetrievedChunk


class Reranker(ABC):
    """Contract for any cross-encoder / reranking backend."""

    @abstractmethod
    def rerank(self, query: str, chunks: list[RetrievedChunk]) -> list[RetrievedChunk]:
        """Re-order chunks by true relevance to the query (best first)."""
        raise NotImplementedError
