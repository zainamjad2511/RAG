import re

from app.config import settings
from app.ingestion.chunker_base import Chunker
from app.providers.documentparser.base import ParsedDocument

# Matches the placeholder docling_parser.py inserts into narrative text at
# the exact position a table or figure occurred. Both asset types get the
# same splice-with-forced-boundary treatment (see FallbackChunker) -
# the dilution risk is the same whether two tables, two figures, or one of
# each land in the same fixed-size window.
ASSET_PLACEHOLDER_RE = re.compile(r"\[(TABLE|FIGURE):([\w-]+)\]")

# Max words of preceding narrative kept immediately before an asset's
# spliced content. Without this cap, an asset sitting late in a long
# unrelated section (e.g. right after a multi-hundred-word legal
# paragraph) inherits all of that leading text into its chunk - confirmed
# live to dilute the chunk's embedding enough that dense retrieval dropped
# it entirely for a query the table directly answered.
#
# HeadingAwareChunker can detect a real section boundary and doesn't need
# the proxy, but still applies the cap: a single section can be long enough
# for the same dilution to happen inside it. FallbackChunker has no heading
# signal at all (some sources genuinely carry none - plenty of real-world
# HTML exposes neither a heading label nor any formatting metadata that
# would let one be inferred), so for it this window is the only defence.
ASSET_CONTEXT_WORDS = 100


def _chunk_record(
    words: list[str],
    table_ids: list[str],
    figure_ids: list[str],
    parent_section_id: str | None = None,
    page_no: int | None = None,
    bboxes: list[tuple[float, float, float, float]] | None = None,
) -> dict:
    """Build one chunk dict. Every Chunker implementation goes through here so
    the key set is identical across them - callers (scripts/ingest_demo.py)
    read `parent_section_id`/`page_no` unconditionally, so a chunker that
    omits them raises KeyError rather than degrading gracefully. That was a
    real bug: FallbackChunker omitted both, and since every document tested so
    far had headings, the fallback path never ran and never surfaced it.
    Values may be None (FallbackChunker works from the flat text string and
    genuinely has no section or page signal); the keys may not be missing."""
    return {
        "text": " ".join(words),
        "table_ids": list(table_ids),
        "figure_ids": list(figure_ids),
        "parent_section_id": parent_section_id,
        "page_no": page_no,
        "bboxes": bboxes,
    }


class FallbackChunker(Chunker):
    """Chunk narrative text that contains [TABLE:<id>]/[FIGURE:<id>]
    placeholders, splicing each asset's embed text (from `asset_texts`) in
    place of its placeholder.

    A chunk boundary is forced around each asset: a single chunk never
    carries more than one asset's spliced content. Two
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

    Returns the chunk dicts described on the Chunker ABC. Having no
    heading or page signal to work from, this strategy always reports
    parent_section_id and page_no as None - it reports them, though; see
    _chunk_record for why that distinction bit once already.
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
                chunks.append(_chunk_record(current_words, current_table_ids, current_figure_ids, bboxes=None))
            current_words = current_words[-chunk_overlap:] if carry_overlap else []
            current_table_ids = []
            current_figure_ids = []

        i = 0
        while i < len(parts):
            for word in parts[i].split():  # narrative segment
                if len(current_words) >= chunk_size:
                    # Don't carry overlap out of a chunk that holds an asset:
                    # the carried tail would be asset text (a table summary,
                    # say) landing in a chunk with no table_id metadata, so
                    # context_piece would never inject that table's raw
                    # markdown for it - silently defeating the backstop the
                    # asset metadata exists to provide.
                    flush(carry_overlap=not (current_table_ids or current_figure_ids))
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
            chunks.append(_chunk_record(current_words, current_table_ids, current_figure_ids, bboxes=None))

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
    reliable heading signal should use FallbackChunker instead, not this
    one with an empty heading set - that would just produce one giant
    unbroken section.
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
        current_bboxes: list[tuple[float, float, float, float]] = []

        def flush(carry_overlap: bool) -> None:
            nonlocal current_words, current_table_ids, current_figure_ids, current_page, current_bboxes
            if current_words:
                chunks.append(
                    _chunk_record(
                        current_words,
                        current_table_ids,
                        current_figure_ids,
                        parent_section_id=current_section,
                        page_no=current_page,
                        bboxes=list(current_bboxes) if current_bboxes else None,
                    )
                )
            current_words = current_words[-chunk_overlap:] if carry_overlap else []
            current_table_ids = []
            current_figure_ids = []
            # An overlap-carried tail is still (approximately) on the page it
            # came from, so its page context is preserved, not reset - only a
            # genuinely fresh start (section/asset boundary) clears it.
            current_page = current_page if carry_overlap else None
            current_bboxes = current_bboxes if carry_overlap else []

        for block in text_blocks:
            if block.is_heading:
                flush(carry_overlap=False)
                current_section = block.text
                current_words = list(block.text.split())
                current_page = block.page_no
                if block.bbox:
                    current_bboxes.append(block.bbox)
                continue

            asset_match = ASSET_PLACEHOLDER_RE.fullmatch(block.text)
            if asset_match:
                kind, asset_id = asset_match.group(1), asset_match.group(2)
                asset_words = asset_texts[asset_id].split()
                if current_table_ids or current_figure_ids or len(current_words) + len(asset_words) > chunk_size:
                    flush(carry_overlap=False)
                if current_page is None:
                    current_page = block.page_no
                if block.bbox and block.bbox not in current_bboxes:
                    current_bboxes.append(block.bbox)
                if len(current_words) > ASSET_CONTEXT_WORDS:
                    current_words = current_words[-ASSET_CONTEXT_WORDS:]
                current_words.extend(asset_words)
                (current_table_ids if kind == "TABLE" else current_figure_ids).append(asset_id)
                continue

            if current_page is None:
                current_page = block.page_no
            if block.bbox and block.bbox not in current_bboxes:
                current_bboxes.append(block.bbox)
            for word in block.text.split():
                if len(current_words) >= chunk_size:
                    # Same asset-metadata reasoning as FallbackChunker above.
                    flush(carry_overlap=not (current_table_ids or current_figure_ids))
                    # A non-carrying flush clears current_page, but we're still
                    # mid-block - re-seed from this block so the remainder of
                    # it doesn't accumulate into a chunk with page_no=None.
                    if current_page is None:
                        current_page = block.page_no
                    if block.bbox and block.bbox not in current_bboxes:
                        current_bboxes.append(block.bbox)
                current_words.append(word)

        flush(carry_overlap=False)
        return chunks
