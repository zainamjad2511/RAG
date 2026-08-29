import pickle
import re
from pathlib import Path

from rank_bm25 import BM25Okapi

from app.providers.keyword.base import KeywordStore
from app.providers.vectorstore.base import Chunk, RetrievedChunk


def _tokenize(text: str) -> list[str]:
    return re.findall(r"[a-z0-9]+", text.lower())


class BM25KeywordStore(KeywordStore):
    """BM25 keyword search, persisted to a pickle file. Rebuilds the index
    in-memory from the persisted (id, text, metadata) records on every
    upsert - fine at this corpus size (~1-2k chunks); would need a smarter
    incremental approach well before that stops being true."""

    def __init__(self, persist_path: str = "./data/bm25_index.pkl") -> None:
        self._persist_path = Path(persist_path)
        self._ids: list[str] = []
        self._texts: list[str] = []
        self._metadatas: list[dict] = []
        self._bm25: BM25Okapi | None = None

        if self._persist_path.exists():
            with open(self._persist_path, "rb") as f:
                data = pickle.load(f)
            self._ids, self._texts, self._metadatas = data["ids"], data["texts"], data["metadatas"]
            self._rebuild_index()

    def _rebuild_index(self) -> None:
        tokenized = [_tokenize(t) for t in self._texts]
        self._bm25 = BM25Okapi(tokenized) if tokenized else None

    def upsert(self, chunks: list[Chunk]) -> None:
        existing = {id_: i for i, id_ in enumerate(self._ids)}
        for chunk in chunks:
            if chunk.id in existing:
                i = existing[chunk.id]
                self._texts[i] = chunk.text
                self._metadatas[i] = chunk.metadata
            else:
                self._ids.append(chunk.id)
                self._texts.append(chunk.text)
                self._metadatas.append(chunk.metadata)

        self._rebuild_index()
        self._persist()

    def delete_by_doc(self, doc_id: str) -> None:
        keep = [i for i, m in enumerate(self._metadatas) if m.get("doc_id") != doc_id]
        if len(keep) == len(self._ids):
            return

        self._ids = [self._ids[i] for i in keep]
        self._texts = [self._texts[i] for i in keep]
        self._metadatas = [self._metadatas[i] for i in keep]
        self._rebuild_index()
        self._persist()

    def _persist(self) -> None:
        self._persist_path.parent.mkdir(parents=True, exist_ok=True)
        with open(self._persist_path, "wb") as f:
            pickle.dump({"ids": self._ids, "texts": self._texts, "metadatas": self._metadatas}, f)

    def query(self, query_text: str, top_k: int = 5) -> list[RetrievedChunk]:
        if self._bm25 is None:
            return []

        scores = self._bm25.get_scores(_tokenize(query_text))
        ranked = sorted(range(len(scores)), key=lambda i: scores[i], reverse=True)[:top_k]
        return [
            RetrievedChunk(id=self._ids[i], text=self._texts[i], metadata=self._metadatas[i], score=float(scores[i]))
            for i in ranked
        ]
