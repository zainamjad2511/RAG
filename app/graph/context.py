"""Shared context-building logic for any node that reads retrieved_docs
(evaluator, generator, ...). A single source of truth matters here: if only
the generator applied table injection, the evaluator would judge
sufficiency against incomplete context (a chunk that just references a
table, with no numbers) and reject it even when the generator would have
had everything it needed - exactly the bug this was split out to fix."""

from app.config import get_table_store


def context_piece(chunk) -> str:
    """A table_summary chunk's .text is a lossy summary meant only for
    retrieval matching - swap it for the exact raw table before it reaches
    the LLM. A narrative chunk that merely *references* a table keeps its
    own text (that's the surrounding explanation) and gets the raw table
    appended alongside it, not replacing it."""
    table_id = chunk.metadata.get("table_id")
    if not table_id:
        return chunk.text

    table = get_table_store().get(table_id)
    if table is None:
        return chunk.text

    if chunk.metadata.get("type") == "table_summary":
        return table.markdown
    return f"{chunk.text}\n\nReferenced table:\n{table.markdown}"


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
