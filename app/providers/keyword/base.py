from abc import ABC, abstractmethod

from app.providers.vectorstore.base import Chunk, RetrievedChunk


class KeywordStore(ABC):
    """Contract for any sparse/keyword search backend (BM25, ...). Mirrors
    VectorStore's shape so dense and sparse retrieval can be called the same
    way and their results fused (RRF) or compared directly."""

    @abstractmethod
    def upsert(self, chunks: list[Chunk]) -> None:
        raise NotImplementedError

    @abstractmethod
    def query(self, query_text: str, top_k: int = 5) -> list[RetrievedChunk]:
        raise NotImplementedError
