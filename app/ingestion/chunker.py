import re

from app.config import settings
from app.ingestion.chunker_base import Chunker
from app.providers.documentparser.base import ParsedDocument

# Matches the placeholder docling_parser.py inserts into narrative text at
# the exact position a table or figure occurred. Both asset types get the
# same splice-with-forced-boundary treatment (see chunk_text_with_assets) -
# the dilution risk is the same whether two tables, two figures, or one of
# each land in the same fixed-size window.
ASSET_PLACEHOLDER_RE = re.compile(r"\[(TABLE|FIGURE):([\w-]+)\]")

# Max words of preceding narrative kept immediately before an asset's
# spliced content. Without this cap, an asset sitting late in a long
# unrelated section (e.g. right after a multi-hundred-word tariffs/legal
# paragraph) inherits all of that leading text into its chunk - confirmed
# live to dilute the chunk's embedding enough that dense retrieval dropped
# it entirely for a query the table directly answered. SEC HTML doesn't
# reliably mark section headings (checked: Docling's HTML backend has
# neither a heading label nor formatting metadata for this filing's section
# titles), so we can't detect "start of a new section" directly - trimming
# to a short recent window is a cheap proxy that still keeps the
# sentence(s) actually introducing the asset.
ASSET_CONTEXT_WORDS = 100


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


class FallbackChunker(Chunker):
    """Chunk narrative text that contains [TABLE:<id>]/[FIGURE:<id>]
    placeholders, splicing each asset's embed text (from `asset_texts`) in
    place of its placeholder.

    Unlike chunk_text(), a chunk boundary is forced around each asset: a
    single chunk never carries more than one asset's spliced content. Two
    assets that sit close together in the source document (common right
    after each other, e.g. back-to-back segment/product breakdown tables)
    would otherwise land in the same fixed-size window and dilute the
    resulting embedding across two unrelated topics - confirmed live to
    cause a real retrieval miss (a chunk covering both a segment-revenue
    table and a products-revenue table failed to surface for a
    segment-revenue query, even though the text was present, because dense
    similarity search dropped the multi-topic embedding from its
    candidates). Narrative-only stretches are still windowed normally, with
    overlap carried across the split.

    The amount of narrative allowed immediately before an asset is also
    capped at ASSET_CONTEXT_WORDS, for the same reason: an asset late in a
    long, unrelated section would otherwise inherit that whole section into
    its chunk (see ASSET_CONTEXT_WORDS docstring above).

    Returns a list of {"text": str, "table_ids": list[str], "figure_ids": list[str]}.
    """
    
    def chunk(
        self,
        parsed_document: ParsedDocument,
        asset_texts: dict[str, str],
        chunk_size: int | None = None,
        chunk_overlap: int | None = None,
    ) -> list[dict]:
        text = parsed_document.text
        chunk_size = chunk_size or settings.chunk_size
        chunk_overlap = chunk_overlap or settings.chunk_overlap
        if chunk_overlap >= chunk_size:
            raise ValueError("chunk_overlap must be smaller than chunk_size")

        # Two capture groups (kind, id) means re.split interleaves both:
        # [text, kind, id, text, kind, id, ..., text].
        parts = ASSET_PLACEHOLDER_RE.split(text)

        chunks: list[dict] = []
        current_words: list[str] = []
        current_table_ids: list[str] = []
        current_figure_ids: list[str] = []

        def flush(carry_overlap: bool) -> None:
            nonlocal current_words, current_table_ids, current_figure_ids
            if current_words:
                chunks.append(
                    {
                        "text": " ".join(current_words),
                        "table_ids": list(current_table_ids),
                        "figure_ids": list(current_figure_ids),
                    }
                )
            current_words = current_words[-chunk_overlap:] if carry_overlap else []
            current_table_ids = []
            current_figure_ids = []

        i = 0
        while i < len(parts):
            for word in parts[i].split():  # narrative segment
                if len(current_words) >= chunk_size:
                    flush(carry_overlap=True)
                current_words.append(word)
            if i + 2 >= len(parts):
                break
            kind, asset_id = parts[i + 1], parts[i + 2]
            asset_words = asset_texts[asset_id].split()
            if current_table_ids or current_figure_ids or len(current_words) + len(asset_words) > chunk_size:
                flush(carry_overlap=False)
            if len(current_words) > ASSET_CONTEXT_WORDS:
                current_words = current_words[-ASSET_CONTEXT_WORDS:]
            current_words.extend(asset_words)
            (current_table_ids if kind == "TABLE" else current_figure_ids).append(asset_id)
            i += 3

        if current_words:
            chunks.append(
                {"text": " ".join(current_words), "table_ids": list(current_table_ids), "figure_ids": list(current_figure_ids)}
            )

        return chunks


class HeadingAwareChunker(Chunker):
    """Heading-aware chunking strategy (Seam 5's default when reliable
    heading structure exists - see docs/multimodal-ingestion-architecture.md).
    Not a different algorithm from FallbackChunker, an extension of
    it: the same one-asset-per-chunk forced boundary and ASSET_CONTEXT_WORDS
    cap apply here too, plus a forced boundary at every heading transition.
    Operates on ParsedDocument.text_blocks (page/heading-tagged units)
    rather than a flat placeholder string, since that structure is exactly
    what's needed to know where a section starts.

    Unlike an asset boundary, overlap is never carried across a heading
    boundary - blending the tail of one section into the next section's
    first chunk would defeat the point of having clean section boundaries
    at all.

    Returns a list of {"text": str, "table_ids": list[str],
    "figure_ids": list[str], "parent_section_id": str | None,
    "page_no": int | None}. `page_no` is the page the chunk's content
    started on - a citation-granularity approximation, not exact for
    chunks that happen to straddle a page boundary (see architecture doc
    §5.1/§6.4 - this is the data citations are built from). Callers without
    reliable heading signal should use chunk_text_with_assets instead, not
    this function with an empty heading set - that would just produce one
    giant unbroken section.
    """
    
    def chunk(
        self,
        parsed_document: ParsedDocument,
        asset_texts: dict[str, str],
        chunk_size: int | None = None,
        chunk_overlap: int | None = None,
    ) -> list[dict]:
        text_blocks = parsed_document.text_blocks
        chunk_size = chunk_size or settings.chunk_size
        chunk_overlap = chunk_overlap or settings.chunk_overlap
        if chunk_overlap >= chunk_size:
            raise ValueError("chunk_overlap must be smaller than chunk_size")

        chunks: list[dict] = []
        current_words: list[str] = []
        current_table_ids: list[str] = []
        current_figure_ids: list[str] = []
        current_section: str | None = None
        current_page: int | None = None

        def flush(carry_overlap: bool) -> None:
            nonlocal current_words, current_table_ids, current_figure_ids, current_page
            if current_words:
                chunks.append(
                    {
                        "text": " ".join(current_words),
                        "table_ids": list(current_table_ids),
                        "figure_ids": list(current_figure_ids),
                        "parent_section_id": current_section,
                        "page_no": current_page,
                    }
                )
            current_words = current_words[-chunk_overlap:] if carry_overlap else []
            current_table_ids = []
            current_figure_ids = []
            # An overlap-carried tail is still (approximately) on the page it
            # came from, so its page context is preserved, not reset - only a
            # genuinely fresh start (section/asset boundary) clears it.
            current_page = current_page if carry_overlap else None

        for block in text_blocks:
            if block.is_heading:
                flush(carry_overlap=False)
                current_section = block.text
                current_words = list(block.text.split())
                current_page = block.page_no
                continue

            asset_match = ASSET_PLACEHOLDER_RE.fullmatch(block.text)
            if asset_match:
                kind, asset_id = asset_match.group(1), asset_match.group(2)
                asset_words = asset_texts[asset_id].split()
                if current_table_ids or current_figure_ids or len(current_words) + len(asset_words) > chunk_size:
                    flush(carry_overlap=False)
                if current_page is None:
                    current_page = block.page_no
                if len(current_words) > ASSET_CONTEXT_WORDS:
                    current_words = current_words[-ASSET_CONTEXT_WORDS:]
                current_words.extend(asset_words)
                (current_table_ids if kind == "TABLE" else current_figure_ids).append(asset_id)
                continue

            if current_page is None:
                current_page = block.page_no
            for word in block.text.split():
                if len(current_words) >= chunk_size:
                    flush(carry_overlap=True)
                current_words.append(word)

        flush(carry_overlap=False)
        return chunks
