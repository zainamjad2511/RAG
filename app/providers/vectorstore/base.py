from abc import ABC, abstractmethod
from dataclasses import dataclass, field
from typing import Any


@dataclass
class Chunk:
    """One embedded unit of text plus its source metadata."""

    id: str
    text: str
    embedding: list[float]
    metadata: dict[str, Any] = field(default_factory=dict)


@dataclass
class RetrievedChunk:
    """A chunk returned from a similarity search, with its match score."""

    id: str
    text: str
    metadata: dict[str, Any]
    score: float


class VectorStore(ABC):
    """Contract for any vector database backend (Chroma, ...)."""

    @abstractmethod
    def upsert(self, chunks: list[Chunk]) -> None:
        """Insert or update chunks (and their embeddings) in the store."""
        raise NotImplementedError

    @abstractmethod
    def query(self, embedding: list[float], top_k: int = 5) -> list[RetrievedChunk]:
        """Return the top_k chunks most similar to the given embedding."""
        raise NotImplementedError
