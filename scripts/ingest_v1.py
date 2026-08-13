"""
Ingest pipeline: parse -> chunk -> embed -> upsert every downloaded SEC
filing into both the dense vector store and the sparse BM25 keyword store
(V2's hybrid retrieval needs both), via the provider interfaces / config.py
only.

Usage: python -m scripts.ingest_v1
"""

import time
from pathlib import Path

from app.config import get_embedding_provider, get_keyword_store, get_vector_store
from app.ingestion.chunker import chunk_text
from app.ingestion.parser import parse_filing
from app.providers.vectorstore.base import Chunk

FILINGS_ROOT = Path("sec-edgar-filings")


def find_filings() -> list[dict]:
    """Discover every primary-document.html under sec-edgar-filings/<TICKER>/<FORM>/<ACCESSION>/."""
    filings = []
    for html_path in FILINGS_ROOT.glob("*/*/*/primary-document.html"):
        ticker, form, accession = html_path.parts[-4], html_path.parts[-3], html_path.parts[-2]
        filings.append({"ticker": ticker, "form": form, "accession": accession, "path": html_path})
    return filings


def main() -> None:
    embedder = get_embedding_provider()
    store = get_vector_store()
    keyword_store = get_keyword_store()

    filings = find_filings()
    print(f"Found {len(filings)} filings to ingest.\n")

    total_chunks = 0
    t_start = time.time()

    for filing in filings:
        t0 = time.time()
        text = parse_filing(str(filing["path"]))
        chunks = chunk_text(text)
        vectors = embedder.embed(chunks)

        doc_chunks = [
            Chunk(
                id=f"{filing['ticker']}-{filing['form']}-{filing['accession']}-{i}",
                text=chunk,
                embedding=vector,
                metadata={
                    "ticker": filing["ticker"],
                    "form": filing["form"],
                    "accession": filing["accession"],
                    "chunk_index": i,
                },
            )
            for i, (chunk, vector) in enumerate(zip(chunks, vectors))
        ]
        store.upsert(doc_chunks)
        keyword_store.upsert(doc_chunks)
        total_chunks += len(doc_chunks)

        print(f"{filing['ticker']:5s} {filing['form']:5s}  {len(doc_chunks):4d} chunks  {time.time() - t0:.1f}s")

    print(f"\nIngested {total_chunks} chunks from {len(filings)} filings in {time.time() - t_start:.1f}s")


if __name__ == "__main__":
    main()
