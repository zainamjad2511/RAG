"""
V0 definition of done: ingest one hardcoded sentence, embed it, store it,
retrieve it, and get an LLM to answer a question about it - using only the
provider interfaces via config.py's factories, zero hardcoded vendor calls.
"""

import asyncio
import time

from app.config import get_embedding_provider, get_llm_provider, settings
from app.providers.vectorstore.base import Chunk
from app.providers.vectorstore.chroma_store import ChromaStore

FACT = "Apple reported total net sales of $391 billion for fiscal year 2025."
QUESTION = "What were Apple's total net sales for fiscal year 2025?"


async def main() -> None:
    embedder = get_embedding_provider()
    # Deliberately NOT get_vector_store() - that points at the real,
    # production-data path (settings.chroma_persist_path). Using it here
    # once silently polluted the real corpus with this throwaway fact,
    # which later got retrieved for a real query and broke response parsing.
    store = ChromaStore(persist_path=f"{settings.chroma_persist_path}_smoketest", collection_name="smoketest")
    llm = get_llm_provider()

    t0 = time.time()
    fact_vector = embedder.embed([FACT])[0]
    print(f"[embed]    {time.time() - t0:.2f}s  dim={len(fact_vector)}")

    t0 = time.time()
    store.upsert([Chunk(id="v0-smoketest-1", text=FACT, embedding=fact_vector, metadata={"source": "v0-smoketest"})])
    print(f"[store]    {time.time() - t0:.2f}s")

    t0 = time.time()
    question_vector = embedder.embed([QUESTION])[0]
    results = store.query(question_vector, top_k=1)
    retrieved = results[0]
    print(f"[retrieve] {time.time() - t0:.2f}s  score={retrieved.score:.4f}  text={retrieved.text!r}")

    prompt = f"Context: {retrieved.text}\n\nQuestion: {QUESTION}\n\nAnswer using only the context above."
    t0 = time.time()
    answer = await llm.complete(prompt)
    print(f"[generate] {time.time() - t0:.2f}s")
    print(f"\nAnswer: {answer}")


if __name__ == "__main__":
    asyncio.run(main())
