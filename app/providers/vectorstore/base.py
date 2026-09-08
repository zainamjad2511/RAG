from abc import ABC, abstractmethod
from dataclasses import dataclass, field
from typing import Any


@dataclass
class Chunk:
    """One embedded unit of text plus its source metadata."""

    id: str
    text: str
    embedding: list[float] | None = None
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

    @abstractmethod
    def list_documents(self) -> list[dict]:
        """Distinct documents currently in the store, as
        {"doc_id", "doc_title", "source_filename", "doc_summary", "chunk_count"}.
        `doc_summary` (a 2-3 sentence, LLM-generated topic summary written at
        ingestion time - see app/ingestion/document_summary.py) is None for
        documents ingested before it existed, or if generation failed.

        This is what lets a node describe the library to an LLM (see
        app/graph/corpus.py) without anyone having to maintain a
        hand-written list that drifts out of sync with what's ingested."""
        raise NotImplementedError

    @abstractmethod
    def delete_by_doc(self, doc_id: str) -> None:
        """Remove every chunk belonging to a document.

        Upsert alone does not make re-ingestion idempotent: chunk ids are
        positional ({doc_id}-{i}), so re-ingesting a document that now yields
        *fewer* chunks leaves the tail of the previous run orphaned in the
        store - still retrievable, still carrying stale text, with nothing to
        overwrite it. Callers delete a document before re-upserting it."""
        raise NotImplementedError

    @abstractmethod
    def get_by_metadata(self, key: str, value: Any) -> list[Chunk]:
        """Fetch all chunks matching a metadata key-value pair."""
        raise NotImplementedError
