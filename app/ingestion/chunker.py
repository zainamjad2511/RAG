import re

from app.config import settings

# Matches the placeholder docling_parser.py inserts into narrative text at
# the exact position a table occurred.
TABLE_PLACEHOLDER_RE = re.compile(r"\[TABLE:([\w-]+)\]")

# Max words of preceding narrative kept immediately before a table's spliced
# content. Without this cap, a table sitting late in a long unrelated section
# (e.g. right after a multi-hundred-word tariffs/legal paragraph) inherits all
# of that leading text into its chunk - confirmed live to dilute the chunk's
# embedding enough that dense retrieval dropped it entirely for a query the
# table directly answered. SEC HTML doesn't reliably mark section headings
# (checked: Docling's HTML backend has neither a heading label nor formatting
# metadata for this filing's section titles), so we can't detect "start of a
# new section" directly - trimming to a short recent window is a cheap proxy
# that still keeps the sentence(s) actually introducing the table.
TABLE_CONTEXT_WORDS = 100


def chunk_text(text: str, chunk_size: int | None = None, chunk_overlap: int | None = None) -> list[str]:
    """Split text into overlapping word-count windows.

    Word count is a simple, dependency-free stand-in for token count - close
    enough for chunk sizing (a real tokenizer would only shift the count by
    ~20-30%, not change the retrieval behavior this is tuning for).
    """
    chunk_size = chunk_size or settings.chunk_size
    chunk_overlap = chunk_overlap or settings.chunk_overlap
    if chunk_overlap >= chunk_size:
        raise ValueError("chunk_overlap must be smaller than chunk_size")

    words = text.split()
    if not words:
        return []

    step = chunk_size - chunk_overlap
    chunks = []
    for start in range(0, len(words), step):
        window = words[start : start + chunk_size]
        chunks.append(" ".join(window))
        if start + chunk_size >= len(words):
            break
    return chunks


def chunk_text_with_tables(
    text: str,
    table_texts: dict[str, str],
    chunk_size: int | None = None,
    chunk_overlap: int | None = None,
) -> list[dict]:
    """Chunk narrative text that contains [TABLE:<id>] placeholders, splicing
    each table's embed text (summary + row labels, from `table_texts`) in
    place of its placeholder.

    Unlike chunk_text(), a chunk boundary is forced around each table: a
    single chunk never carries more than one table's spliced content. Two
    tables that sit close together in the source document (common right
    after each other, e.g. back-to-back segment/product breakdown tables)
    would otherwise land in the same fixed-size window and dilute the
    resulting embedding across two unrelated topics - confirmed live to
    cause a real retrieval miss (a chunk covering both a segment-revenue
    table and a products-revenue table failed to surface for a
    segment-revenue query, even though the text was present, because dense
    similarity search dropped the multi-topic embedding from its
    candidates). Narrative-only stretches are still windowed normally, with
    overlap carried across the split.

    The amount of narrative allowed immediately before a table is also
    capped at TABLE_CONTEXT_WORDS, for the same reason: a table late in a
    long, unrelated section would otherwise inherit that whole section into
    its chunk (see TABLE_CONTEXT_WORDS docstring above).

    Returns a list of {"text": str, "table_ids": list[str]}.
    """
    chunk_size = chunk_size or settings.chunk_size
    chunk_overlap = chunk_overlap or settings.chunk_overlap
    if chunk_overlap >= chunk_size:
        raise ValueError("chunk_overlap must be smaller than chunk_size")

    parts = TABLE_PLACEHOLDER_RE.split(text)  # [text, id, text, id, ..., text]

    chunks: list[dict] = []
    current_words: list[str] = []
    current_table_ids: list[str] = []

    def flush(carry_overlap: bool) -> None:
        nonlocal current_words, current_table_ids
        if current_words:
            chunks.append({"text": " ".join(current_words), "table_ids": list(current_table_ids)})
        current_words = current_words[-chunk_overlap:] if carry_overlap else []
        current_table_ids = []

    for i, part in enumerate(parts):
        if i % 2 == 0:  # narrative segment
            for word in part.split():
                if len(current_words) >= chunk_size:
                    flush(carry_overlap=True)
                current_words.append(word)
        else:  # table id
            table_words = table_texts[part].split()
            if current_table_ids or len(current_words) + len(table_words) > chunk_size:
                flush(carry_overlap=False)
            if len(current_words) > TABLE_CONTEXT_WORDS:
                current_words = current_words[-TABLE_CONTEXT_WORDS:]
            current_words.extend(table_words)
            current_table_ids.append(part)

    if current_words:
        chunks.append({"text": " ".join(current_words), "table_ids": list(current_table_ids)})

    return chunks
