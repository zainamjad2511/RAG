import chromadb
from typing import Any

from app.providers.vectorstore.base import Chunk, RetrievedChunk, VectorStore


class ChromaStore(VectorStore):
    """Local, on-disk Chroma vector store."""

    def __init__(self, persist_path: str = "./data/chroma", collection_name: str = "documents") -> None:
        client = chromadb.PersistentClient(path=persist_path)
        self._collection = client.get_or_create_collection(collection_name)

    def upsert(self, chunks: list[Chunk]) -> None:
        self._collection.upsert(
            ids=[c.id for c in chunks],
            embeddings=[c.embedding for c in chunks],
            documents=[c.text for c in chunks],
            metadatas=[c.metadata for c in chunks],
        )

    def list_documents(self) -> list[dict]:
        # Chroma has no "distinct" query, so this pulls every chunk's
        # metadata and folds it down. Metadata-only (no documents, no
        # embeddings) keeps it cheap at this corpus size; callers are
        # expected to cache rather than call it per request.
        result = self._collection.get(include=["metadatas"])

        by_doc: dict[str, dict] = {}
        for metadata in result["metadatas"] or []:
            doc_id = metadata.get("doc_id")
            if doc_id is None:
                continue
            entry = by_doc.get(doc_id)
            if entry is None:
                by_doc[doc_id] = {
                    "doc_id": doc_id,
                    "doc_title": metadata.get("doc_title"),
                    "source_filename": metadata.get("source_filename"),
                    # "" for documents ingested before doc_summary existed,
                    # or where generation failed - not an error, just
                    # nothing extra to tell the orchestrator beyond the title.
                    "doc_summary": metadata.get("doc_summary") or None,
                    "chunk_count": 1,
                }
            else:
                entry["chunk_count"] += 1

        return sorted(by_doc.values(), key=lambda d: (d["doc_title"] or d["doc_id"]))

    def delete_by_doc(self, doc_id: str) -> None:
        self._collection.delete(where={"doc_id": doc_id})

    def query(self, embedding: list[float], top_k: int = 5) -> list[RetrievedChunk]:
        result = self._collection.query(query_embeddings=[embedding], n_results=top_k)

        return [
            RetrievedChunk(
                id=result["ids"][0][i],
                text=result["documents"][0][i],
                metadata=result["metadatas"][0][i],
                # Chroma returns squared-L2 *distance* by default (lower = more similar);
                # invert to a similarity score so callers see "higher = more relevant".
                score=1.0 / (1.0 + result["distances"][0][i]),
            )
            for i in range(len(result["ids"][0]))
        ]

    def get_by_metadata(self, key: str, value: Any) -> list[Chunk]:
        result = self._collection.get(where={key: value}, include=["documents", "metadatas"])
        if not result["ids"]:
            return []
        return [
            Chunk(
                id=result["ids"][i],
                text=result["documents"][i],
                metadata=result["metadatas"][i]
            )
            for i in range(len(result["ids"]))
        ]
