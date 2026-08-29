import chromadb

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
