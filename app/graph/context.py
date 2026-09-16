"""Shared context-building logic for any node that reads retrieved_docs
(evaluator, generator, ...). A single source of truth matters here: if only
the generator applied table injection, the evaluator would judge
sufficiency against incomplete context (a chunk that just references a
table, with no numbers) and reject it even when the generator would have
had everything it needed - exactly the bug this was split out to fix."""

import json

from app.config import get_figure_store, get_table_store


def _split_ids(chunk, key: str) -> list[str]:
    return [v for v in chunk.metadata.get(key, "").split(",") if v]


def context_piece(chunk) -> str:
    """Ingestion embeds each table's summary (and each figure's caption)
    inline in the surrounding narrative text, not as a separate floating
    chunk, so chunk.text is always real content worth keeping on its own.

    table_id metadata marks tables whose content is already embedded in
    this chunk - the raw markdown still gets swapped in, since the embedded
    text is a deliberately lossy summary (see scripts/ingest_demo.py).
    figure_id marks figures already embedded here too, but nothing further
    is injected for them - a figure's embedded caption already IS its exact
    content, not a summary needing a backstop (see figure_caption.py for
    why), and the stored image is of no use to a text-only LLM.

    ref_table_id/ref_figure_id mark assets this chunk's prose explicitly
    references ("see note 3 on slide 9") without embedding - since nothing
    of that asset is otherwise present in chunk.text, its content is always
    injected for these, table or figure alike.
    """
    pieces = [chunk.text]

    table_ids = _split_ids(chunk, "table_id")
    if table_ids:
        table_store = get_table_store()
        tables = [t for tid in table_ids if (t := table_store.get(tid)) is not None]
        if tables:
            pieces.append("Referenced table(s):\n" + "\n\n".join(t.markdown for t in tables))

    ref_table_ids = _split_ids(chunk, "ref_table_id")
    if ref_table_ids:
        table_store = get_table_store()
        tables = [t for tid in ref_table_ids if (t := table_store.get(tid)) is not None]
        if tables:
            pieces.append("Also referenced elsewhere in this excerpt - table(s):\n" + "\n\n".join(t.markdown for t in tables))

    ref_figure_ids = _split_ids(chunk, "ref_figure_id")
    if ref_figure_ids:
        figure_store = get_figure_store()
        figures = [f for fid in ref_figure_ids if (f := figure_store.get(fid)) is not None]
        if figures:
            # transcript is part of the FigureRecord contract but no parser
            # populates it yet - DoclingPdfParser always sets it to None, so
            # today this is caption-only. PPTX/HTML sources (Track 2) carry
            # real alt-text/speaker-note transcripts, which is what the field
            # is here for.
            figure_texts = [f.caption + (f"\n{f.transcript}" if f.transcript else "") for f in figures]
            pieces.append("Also referenced elsewhere in this excerpt - figure(s):\n" + "\n\n".join(figure_texts))

    return "\n\n".join(pieces)


def build_context(retrieved_docs: list, max_words: int = 2000) -> tuple[str, list[dict]]:
    """Greedily add pieces (already relevance-ordered by rerank) until
    hitting a word budget. Injecting full raw tables (not just short
    summaries) for several chunks at once can add up fast - a small local
    model (e.g. a 4096-token context Llama) can blow its limit on a prompt
    that a larger model would handle fine. Word count is a conservative
    proxy for tokens, same reasoning as the chunker's word-based sizing.

    Each piece is prefixed with a "[N]" marker and returns a parallel
    `sources` list ({"index", "source_filename", "doc_title", "page_no"})
    - this is what makes citations possible without trusting the LLM to
    write citation text itself (see docs/multimodal-ingestion-architecture.md
    §5.1/§6.4): the model is asked to reference [N], never to state a
    filename or page number on its own, and the caller resolves N against
    this list - a number the model invents outside 1..len(sources) simply
    doesn't resolve to anything, the same "never invent an id" discipline
    already used in reference_linker.py.
    """
    pieces = []
    sources: list[dict] = []
    word_count = 0
    for chunk in retrieved_docs:
        piece = context_piece(chunk)
        piece_words = len(piece.split())
        if pieces and word_count + piece_words > max_words:
            break
        index = len(pieces) + 1
        pieces.append(f"[{index}] {piece}")
        bboxes = json.loads(chunk.metadata.get("bboxes")) if chunk.metadata.get("bboxes") else []
        
        ref_table_ids = _split_ids(chunk, "ref_table_id")
        if ref_table_ids:
            table_store = get_table_store()
            for tid in ref_table_ids:
                if t := table_store.get(tid):
                    if t.bbox:
                        bboxes.append(t.bbox)
                        
        ref_figure_ids = _split_ids(chunk, "ref_figure_id")
        if ref_figure_ids:
            figure_store = get_figure_store()
            for fid in ref_figure_ids:
                if f := figure_store.get(fid):
                    if f.bbox:
                        bboxes.append(f.bbox)
                        
        unique_bboxes = []
        for b in bboxes:
            tb = tuple(b)
            if tb not in unique_bboxes:
                unique_bboxes.append(tb)

        sources.append(
            {
                "index": index,
                "source_filename": chunk.metadata.get("source_filename"),
                "doc_title": chunk.metadata.get("doc_title"),
                "page_no": chunk.metadata.get("page_no"),
                "doc_id": chunk.metadata.get("doc_id"),
                "bboxes": unique_bboxes,
            }
        )
        word_count += piece_words
    return "\n\n".join(pieces), sources
