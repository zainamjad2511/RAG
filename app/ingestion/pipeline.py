import asyncio
import json
import logging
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
    get_log_store,
)
from app.ingestion.context_builder import get_asset_context
from app.ingestion.document_summary import generate_document_summary
from app.ingestion.figure_caption import generate_figure_caption
from app.ingestion.reference_linker import find_referenced_ids, build_asset_mapping
from app.ingestion.table_summary import generate_table_summary
from app.providers.figurestore.base import FigureRecord
from app.providers.tablestore.base import TableRecord
from app.providers.vectorstore.base import Chunk

logger = logging.getLogger("agentic_rag.ingestion")

async def ingest_document(doc_id: str, path: str, title: str) -> tuple[int, int, int]:
    parser = get_document_parser("pdf")
    table_store = get_table_store()
    figure_store = get_figure_store()

    for store in (get_vector_store(), get_keyword_store(), table_store, figure_store):
        store.delete_by_doc(doc_id)

    t0 = time.time()
    parsed = await asyncio.to_thread(parser.parse, path, doc_id=doc_id)
    logger.info("parsed %s: %d tables, %d figures, %.1fs", doc_id, len(parsed.tables), len(parsed.figures), time.time() - t0)

    t0 = time.time()
    try:
        doc_summary = await generate_document_summary(parsed.text)
    except Exception as e:
        logger.warning("%s: DOCUMENT SUMMARY FAILED - %r, orchestrator will only see the title", doc_id, e)
        doc_summary = None
    logger.info("document summary for %s: %.1fs", doc_id, time.time() - t0)

    metadata_base = {
        "doc_id": doc_id,
        "source_filename": Path(path).name,
        "doc_title": title,
        "doc_summary": doc_summary or "",
    }

    embed_text_by_id: dict[str, str] = {}

    t0 = time.time()
    for table in parsed.tables:
        if table.caption:
            summary = table.caption
        else:
            try:
                context = get_asset_context(parsed.text_blocks, table.id)
                summary = await generate_table_summary(table.markdown, context_text=context)
            except Exception as e:
                logger.warning("%s: TABLE SUMMARY FAILED - %r, using placeholder", table.id, e)
                get_log_store().log_ingestion_warning(doc_id, "table_summary_failed", f"table={table.id} error={e}")
                summary = "Table summary unavailable (failed at ingestion time)."
        table_store.save(
            TableRecord(
                id=table.id,
                doc_id=doc_id,
                markdown=table.markdown,
                summary=summary,
                page_no=table.page_no,
                bbox=table.bbox,
            )
        )
        row_label_text = " ".join(table.row_labels)
        embed_text_by_id[table.id] = f"{summary} {row_label_text}".strip()
    logger.info("table summaries for %s: %.1fs", doc_id, time.time() - t0)

    t0 = time.time()
    for figure in parsed.figures:
        if figure.caption:
            caption = figure.caption
        else:
            try:
                context = get_asset_context(parsed.text_blocks, figure.id)
                caption = await generate_figure_caption(figure.image, figure.mime_type, has_transcript=False, context_text=context)
            except Exception as e:
                logger.warning("%s: CAPTION FAILED - %r, using placeholder", figure.id, e)
                get_log_store().log_ingestion_warning(doc_id, "figure_caption_failed", f"figure={figure.id} error={e}")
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
                bbox=figure.bbox,
            )
        )
        embed_text_by_id[figure.id] = caption
        await asyncio.sleep(1.0)
    logger.info("figure captions for %s: %.1fs", doc_id, time.time() - t0)

    chunker = get_chunker(parsed)
    get_log_store().log_ingestion_warning(doc_id, "chunker_selection", f"Selected chunker: {type(chunker).__name__}")
    raw_chunks = chunker.chunk(parsed, embed_text_by_id)

    table_mapping = build_asset_mapping(parsed.tables)
    figure_mapping = build_asset_mapping(parsed.figures)

    text_chunks = []
    for chunk in raw_chunks:
        if not chunk["text"]:
            continue
        ref_table_ids, ref_figure_ids = find_referenced_ids(chunk["text"], table_mapping, figure_mapping)
        ref_table_ids -= set(chunk["table_ids"])
        ref_figure_ids -= set(chunk["figure_ids"])
        text_chunks.append(
            {
                "id": f"{doc_id}-{len(text_chunks)}",
                "text": chunk["text"],
                "table_id": ",".join(chunk["table_ids"]),
                "figure_id": ",".join(chunk["figure_ids"]),
                "ref_table_id": ",".join(sorted(ref_table_ids)),
                "ref_figure_id": ",".join(sorted(ref_figure_ids)),
                "parent_section_id": chunk["parent_section_id"] or "",
                "page_no": chunk["page_no"] if chunk["page_no"] is not None else -1,
                "bboxes": json.dumps(chunk.get("bboxes")) if chunk.get("bboxes") else "[]",
            }
        )

    embedder = get_embedding_provider()
    vector_store = get_vector_store()
    keyword_store = get_keyword_store()

    texts = [c["text"] for c in text_chunks]
    vectors = await asyncio.to_thread(embedder.embed, texts)
    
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
                "bboxes": c["bboxes"],
            },
        )
        for i, (c, vector) in enumerate(zip(text_chunks, vectors))
    ]
    vector_store.upsert(chunks)
    keyword_store.upsert(chunks)

    return len(chunks), len(parsed.tables), len(parsed.figures)
