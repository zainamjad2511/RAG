"""
Demo ingestion driver (Track 1, Phase 5): parse both demo PDFs -> summarize
tables / caption figures -> heading-aware chunk (chunk_document) -> embed ->
upsert into the vector + keyword stores, persisting raw tables/figures for
verbatim lookup and citation at generation time.

Deterministic chunk ids ({doc_id}-{i}) + upsert semantics on every store
make this safe to re-run (Section 8.3 - idempotent retries), which matters
here specifically since re-running during development is expected.

Usage: python -m scripts.ingest_demo
"""

import asyncio
import time
from pathlib import Path

from app.config import (
    get_chunker,
    get_document_parser,
    get_embedding_provider,
    get_figure_store,
    get_keyword_store,
    get_table_store,
    get_vector_store,
    get_vision_provider,
)
from app.ingestion.figure_caption import generate_figure_caption
from app.ingestion.reference_linker import find_referenced_ids
from app.ingestion.table_summary import generate_table_summary
from app.ingestion.context_builder import get_asset_context
from app.providers.figurestore.base import FigureRecord
from app.providers.tablestore.base import TableRecord
from app.providers.vectorstore.base import Chunk

DEMO_DOCS = [
    {"doc_id": "valve-handbook", "path": "data/demo_docs/valve_employee_handbook.pdf", "title": "Valve Employee Handbook"},
    {"doc_id": "benefits-guide", "path": "data/demo_docs/benefits_guide.pdf", "title": "SSM Health Benefits Guide"},
]


async def ingest_document(doc_info: dict) -> tuple[int, int, int]:
    doc_id = doc_info["doc_id"]
    path = doc_info["path"]
    metadata_base = {"doc_id": doc_id, "source_filename": Path(path).name, "doc_title": doc_info["title"]}

    parser = get_document_parser("pdf")
    table_store = get_table_store()
    figure_store = get_figure_store()

    t0 = time.time()
    parsed = parser.parse(path, doc_id=doc_id)
    print(f"  parsed: {len(parsed.tables)} tables, {len(parsed.figures)} figures, {time.time() - t0:.1f}s")

    embed_text_by_id: dict[str, str] = {}

    # --- Tables: summarize (LLM), persist raw + page_no, build embed text ---
    t0 = time.time()
    for table in parsed.tables:
        if table.caption:
            summary = table.caption
        else:
            context = get_asset_context(parsed.text_blocks, table.id)
            summary = await generate_table_summary(table.markdown, context_text=context)
        table_store.save(
            TableRecord(
                id=table.id,
                doc_id=doc_id,
                markdown=table.markdown,
                summary=summary,
                page_no=table.page_no,
            )
        )
        row_label_text = " ".join(table.row_labels)
        embed_text_by_id[table.id] = f"{summary} {row_label_text}".strip()
    print(f"  table summaries: {time.time() - t0:.1f}s")

    # --- Figures: caption (vision LLM), persist raw + page_no, build embed text ---
    t0 = time.time()
    for figure in parsed.figures:
        if figure.caption:
            caption = figure.caption
        else:
            try:
                context = get_asset_context(parsed.text_blocks, figure.id)
                caption = await generate_figure_caption(figure.image, figure.mime_type, has_transcript=False, context_text=context)
            except Exception as e:
                print(f"  {figure.id}: CAPTION FAILED - {e!r}, using placeholder")
                caption = "Figure caption unavailable (captioning failed at ingestion time)."
        figure_store.save(
            FigureRecord(
                id=figure.id,
                doc_id=doc_id,
                image=figure.image,
                mime_type=figure.mime_type,
                caption=caption,
                transcript=figure.transcript,
                page_no=figure.page_no,
            )
        )
        embed_text_by_id[figure.id] = caption
        await asyncio.sleep(1.0)  # stay well under Gemini free-tier RPM
    print(f"  figure captions: {time.time() - t0:.1f}s")

    # --- Chunk (dynamic strategy based on heading structure) ---
    chunker = get_chunker(parsed)
    raw_chunks = chunker.chunk(parsed, embed_text_by_id)

    known_table_ids = {t.id for t in parsed.tables}
    known_figure_ids = {f.id for f in parsed.figures}

    text_chunks = []
    for i, chunk in enumerate(raw_chunks):
        if not chunk["text"]:
            continue
        ref_table_ids, ref_figure_ids = find_referenced_ids(chunk["text"], doc_id, known_table_ids, known_figure_ids)
        ref_table_ids -= set(chunk["table_ids"])
        ref_figure_ids -= set(chunk["figure_ids"])
        text_chunks.append(
            {
                "id": f"{doc_id}-{i}",
                "text": chunk["text"],
                "table_id": ",".join(chunk["table_ids"]),
                "figure_id": ",".join(chunk["figure_ids"]),
                "ref_table_id": ",".join(sorted(ref_table_ids)),
                "ref_figure_id": ",".join(sorted(ref_figure_ids)),
                "parent_section_id": chunk["parent_section_id"] or "",
                "page_no": chunk["page_no"] if chunk["page_no"] is not None else -1,
            }
        )

    # --- Embed and upsert ---
    embedder = get_embedding_provider()
    vector_store = get_vector_store()
    keyword_store = get_keyword_store()

    vectors = embedder.embed([c["text"] for c in text_chunks])
    chunks = [
        Chunk(
            id=c["id"],
            text=c["text"],
            embedding=vector,
            metadata={
                **metadata_base,
                "chunk_index": i,
                "table_id": c["table_id"],
                "figure_id": c["figure_id"],
                "ref_table_id": c["ref_table_id"],
                "ref_figure_id": c["ref_figure_id"],
                "parent_section_id": c["parent_section_id"],
                "page_no": c["page_no"],
            },
        )
        for i, (c, vector) in enumerate(zip(text_chunks, vectors))
    ]
    vector_store.upsert(chunks)
    keyword_store.upsert(chunks)

    return len(chunks), len(parsed.tables), len(parsed.figures)


async def main() -> None:
    # Fail fast if the vision provider isn't configured, rather than
    # discovering it 3 minutes into a parse.
    get_vision_provider()

    t_start = time.time()
    total_chunks = 0
    for doc_info in DEMO_DOCS:
        print(f"{doc_info['doc_id']}:")
        t0 = time.time()
        n_chunks, n_tables, n_figures = await ingest_document(doc_info)
        total_chunks += n_chunks
        print(f"  -> {n_chunks} chunks ({n_tables} tables, {n_figures} figures) in {time.time() - t0:.1f}s\n")

    print(f"Ingested {total_chunks} chunks from {len(DEMO_DOCS)} documents in {time.time() - t_start:.1f}s")


if __name__ == "__main__":
    asyncio.run(main())
