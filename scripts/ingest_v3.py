"""
V3 table-aware ingest pipeline: Docling parse (text + structured tables) ->
generate table summaries -> chunk narrative text, splicing each table's
summary inline at its original position with a forced chunk boundary around
it (so the surrounding prose and the table's content get embedded together
as one semantic unit, without diluting the embedding by also pulling in a
second unrelated table) -> embed -> upsert into the vector + keyword stores
-> persist raw tables in TableStore for verbatim lookup at generation time.

Usage: python -m scripts.ingest_v3
"""

import asyncio
import time
from pathlib import Path

from app.config import get_embedding_provider, get_keyword_store, get_table_store, get_vector_store
from app.ingestion.chunker import chunk_text_with_tables
from app.ingestion.docling_parser import parse_filing_with_tables
from app.ingestion.table_summary import generate_table_summary
from app.providers.tablestore.base import TableRecord
from app.providers.vectorstore.base import Chunk

FILINGS_ROOT = Path("sec-edgar-filings")


def find_filings() -> list[dict]:
    filings = []
    for html_path in FILINGS_ROOT.glob("*/*/*/primary-document.html"):
        ticker, form, accession = html_path.parts[-4], html_path.parts[-3], html_path.parts[-2]
        filings.append({"ticker": ticker, "form": form, "accession": accession, "path": html_path})
    return filings


async def ingest_filing(filing: dict) -> tuple[int, int]:
    embedder = get_embedding_provider()
    vector_store = get_vector_store()
    keyword_store = get_keyword_store()
    table_store = get_table_store()

    doc_id = f"{filing['ticker']}-{filing['form']}-{filing['accession']}"
    metadata_base = {"ticker": filing["ticker"], "form": filing["form"], "accession": filing["accession"]}

    t0 = time.time()
    parsed = parse_filing_with_tables(str(filing["path"]), doc_id=doc_id)
    print(f"  parsed: {len(parsed.tables)} tables, {time.time() - t0:.1f}s")

    # --- Tables: summarize (LLM), persist raw, build the text to splice in ---
    t0 = time.time()
    embed_text_by_id = {}
    for table in parsed.tables:
        summary = await generate_table_summary(table.markdown)
        table_store.save(TableRecord(id=table.id, doc_id=doc_id, markdown=table.markdown, summary=summary))
        # Splice summary + row labels into the narrative text, in place of
        # the table itself: a one-sentence summary can miss a specific line
        # item (e.g. "Diluted" EPS) the table actually contains - the raw
        # labels let BM25 catch it by exact term even when the semantic
        # summary doesn't emphasize it. Phrased as a natural sentence, not a
        # "Row labels: a, b, c" list - the cross-encoder reranker judges
        # prose-shaped text more reliably than list-formatted text
        # (confirmed empirically).
        embed_text = summary
        if table.row_labels:
            embed_text += " This table includes rows for " + ", ".join(table.row_labels) + "."
        embed_text_by_id[table.id] = embed_text
    print(f"  table summaries: {time.time() - t0:.1f}s")

    # --- Chunk, splicing each table's summary in at its placeholder with a
    # forced boundary around it (see chunk_text_with_tables docstring). ---
    raw_chunks = chunk_text_with_tables(parsed.text, embed_text_by_id)
    text_chunks = []
    for i, chunk in enumerate(raw_chunks):
        if not chunk["text"]:
            continue
        text_chunks.append({"id": f"{doc_id}-{i}", "text": chunk["text"], "table_id": ",".join(chunk["table_ids"])})

    # --- Embed and upsert ---
    vectors = embedder.embed([c["text"] for c in text_chunks])

    chunks = [
        Chunk(
            id=c["id"],
            text=c["text"],
            embedding=vector,
            metadata={**metadata_base, "chunk_index": i, "table_id": c["table_id"]},
        )
        for i, (c, vector) in enumerate(zip(text_chunks, vectors))
    ]
    vector_store.upsert(chunks)
    keyword_store.upsert(chunks)

    return len(chunks), len(parsed.tables)


async def main() -> None:
    filings = find_filings()
    print(f"Found {len(filings)} filings to ingest.\n")

    total_chunks = 0
    t_start = time.time()
    for filing in filings:
        print(f"{filing['ticker']} {filing['form']}:")
        t0 = time.time()
        n_chunks, n_tables = await ingest_filing(filing)
        total_chunks += n_chunks
        print(f"  -> {n_chunks} chunks ({n_tables} tables) in {time.time() - t0:.1f}s\n")

    print(f"Ingested {total_chunks} chunks from {len(filings)} filings in {time.time() - t_start:.1f}s")


if __name__ == "__main__":
    asyncio.run(main())
