"""Shared context-building logic for any node that reads retrieved_docs
(evaluator, generator, ...). A single source of truth matters here: if only
the generator applied table injection, the evaluator would judge
sufficiency against incomplete context (a chunk that just references a
table, with no numbers) and reject it even when the generator would have
had everything it needed - exactly the bug this was split out to fix."""

from app.config import get_table_store


def context_piece(chunk) -> str:
    """Ingestion embeds each table's summary inline in the surrounding
    narrative text (not as a separate floating chunk), so chunk.text is
    always real content worth keeping. table_id metadata (comma-separated
    if a chunk happens to span more than one table) marks which raw tables
    to append after it, swapping the lossy embedded summary for exact
    numbers before the text reaches the LLM."""
    table_ids = [t for t in chunk.metadata.get("table_id", "").split(",") if t]
    if not table_ids:
        return chunk.text

    table_store = get_table_store()
    tables = [table_store.get(tid) for tid in table_ids]
    tables = [t for t in tables if t is not None]
    if not tables:
        return chunk.text

    referenced = "\n\n".join(t.markdown for t in tables)
    return f"{chunk.text}\n\nReferenced table(s):\n{referenced}"


def build_context(retrieved_docs: list, max_words: int = 2000) -> str:
    """Greedily add pieces (already relevance-ordered by rerank) until
    hitting a word budget. Injecting full raw tables (not just short
    summaries) for several chunks at once can add up fast - a small local
    model (e.g. a 4096-token context Llama) can blow its limit on a prompt
    that a larger model would handle fine. Word count is a conservative
    proxy for tokens, same reasoning as the chunker's word-based sizing."""
    pieces = []
    word_count = 0
    for chunk in retrieved_docs:
        piece = context_piece(chunk)
        piece_words = len(piece.split())
        if pieces and word_count + piece_words > max_words:
            break
        pieces.append(piece)
        word_count += piece_words
    return "\n\n".join(pieces)
