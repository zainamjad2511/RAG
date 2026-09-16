"""Chunker tests.

The headline case is the output *contract*: both implementations must return
the same key set, because scripts/ingest_demo.py reads parent_section_id and
page_no off every chunk unconditionally. FallbackChunker used to omit both,
and since every document tested so far had headings, HeadingAwareChunker was
always selected and the fallback path never ran - so a KeyError sat in the
only code path that handles heading-less documents.
"""

import pytest

from app.ingestion.chunker import (
    ASSET_CONTEXT_WORDS,
    FallbackChunker,
    HeadingAwareChunker,
)
from app.providers.documentparser.base import ParsedDocument, TextBlock

CHUNK_KEYS = {"text", "table_ids", "figure_ids", "parent_section_id", "page_no", "bboxes"}


def flat_doc(text: str) -> ParsedDocument:
    return ParsedDocument(text=text, text_blocks=[TextBlock(text=text)])


def block_doc(*blocks: TextBlock) -> ParsedDocument:
    return ParsedDocument(text="\n".join(b.text for b in blocks), text_blocks=list(blocks))


# --- the contract both implementations owe their caller -----------------


@pytest.mark.parametrize("chunker", [FallbackChunker(), HeadingAwareChunker()])
def test_every_chunk_has_the_full_key_set(chunker):
    doc = block_doc(
        TextBlock(text="Benefits Overview", page_no=3, is_heading=True),
        TextBlock(text="some narrative body text", page_no=3),
        TextBlock(text="[TABLE:t1]", page_no=4),
        TextBlock(text="trailing narrative", page_no=4),
    )
    # FallbackChunker reads .text, HeadingAwareChunker reads .text_blocks -
    # this document carries both, so the same input drives both strategies.
    chunks = chunker.chunk(doc, {"t1": "a table summary"})

    assert chunks
    for chunk in chunks:
        assert set(chunk.keys()) == CHUNK_KEYS


def test_fallback_reports_none_rather_than_omitting_keys():
    """None is the honest value: FallbackChunker works from the flat text
    string and has no section or page signal at all. What it must not do is
    leave the keys out, which is what made it uncallable."""
    chunks = FallbackChunker().chunk(flat_doc("alpha beta gamma"), {})

    assert chunks[0]["parent_section_id"] is None
    assert chunks[0]["page_no"] is None
    assert chunks[0]["bboxes"] is None


# --- the one-asset-per-chunk safety property ----------------------------


@pytest.mark.parametrize("chunker", [FallbackChunker(), HeadingAwareChunker()])
def test_no_chunk_carries_more_than_one_asset(chunker):
    doc = block_doc(
        TextBlock(text="intro text"),
        TextBlock(text="[TABLE:t1]"),
        TextBlock(text="[TABLE:t2]"),
        TextBlock(text="[FIGURE:f1]"),
        TextBlock(text="outro text"),
    )
    asset_texts = {"t1": "first table", "t2": "second table", "f1": "a figure caption"}

    chunks = chunker.chunk(doc, asset_texts)

    for chunk in chunks:
        assert len(chunk["table_ids"]) + len(chunk["figure_ids"]) <= 1


def test_asset_text_lands_in_the_chunk_tagged_with_its_id():
    doc = block_doc(TextBlock(text="lead in"), TextBlock(text="[TABLE:t1]"))

    chunks = HeadingAwareChunker().chunk(doc, {"t1": "PTO accrual summary"})

    tagged = [c for c in chunks if "t1" in c["table_ids"]]
    assert len(tagged) == 1
    assert "PTO accrual summary" in tagged[0]["text"]


def test_asset_chunk_keeps_only_recent_preceding_narrative():
    """An asset late in a long unrelated section must not inherit the whole
    section - that dilutes its embedding enough to lose dense retrieval."""
    long_lead = " ".join(f"w{i}" for i in range(400))
    doc = block_doc(TextBlock(text=long_lead), TextBlock(text="[TABLE:t1]"))

    chunks = HeadingAwareChunker().chunk(doc, {"t1": "table summary here"})

    asset_chunk = next(c for c in chunks if "t1" in c["table_ids"])
    narrative = asset_chunk["text"].replace("table summary here", "").split()
    assert len(narrative) <= ASSET_CONTEXT_WORDS


# --- regression: asset ids must not be dropped by overlap carry ---------


@pytest.mark.parametrize("chunker", [FallbackChunker(), HeadingAwareChunker()])
def test_asset_text_never_carries_into_an_untagged_chunk(chunker):
    """A size-triggered flush used to carry the overlap tail forward while
    resetting the asset ids. When that tail was table-summary text, the next
    chunk held the table's content with no table_id - so context_piece would
    never inject that table's raw markdown for it, silently defeating the
    backstop the metadata exists to provide."""
    # Sized so the asset text reaches into the flushed chunk's overlap tail
    # (190 asset words + 10 narrative = the 200-word boundary, and the 50-word
    # tail is then mostly asset text). With a short asset the tail would be
    # pure narrative and the bug wouldn't manifest at all.
    asset_text = " ".join(f"tbl{i}" for i in range(190))
    trailing = " ".join(f"after{i}" for i in range(600))
    doc = block_doc(TextBlock(text="[TABLE:t1]"), TextBlock(text=trailing))

    chunks = chunker.chunk(doc, {"t1": asset_text}, chunk_size=200, chunk_overlap=50)

    for chunk in chunks:
        # Token-wise, not substring: "tbl1" is a substring of "tbl150".
        has_asset_text = any(w.startswith("tbl") for w in chunk["text"].split())
        if has_asset_text:
            assert chunk["table_ids"] == ["t1"], "asset text present without its id"


# --- heading behavior ---------------------------------------------------


def test_heading_forces_a_chunk_boundary():
    doc = block_doc(
        TextBlock(text="First Section", is_heading=True),
        TextBlock(text="body of the first section"),
        TextBlock(text="Second Section", is_heading=True),
        TextBlock(text="body of the second section"),
    )

    chunks = HeadingAwareChunker().chunk(doc, {})

    sections = [c["parent_section_id"] for c in chunks]
    assert "First Section" in sections
    assert "Second Section" in sections
    for chunk in chunks:
        assert not ("first section" in chunk["text"] and "second section" in chunk["text"])


def test_overlap_never_crosses_a_heading_boundary():
    first_body = " ".join(f"a{i}" for i in range(30))
    doc = block_doc(
        TextBlock(text="Section One", is_heading=True),
        TextBlock(text=first_body),
        TextBlock(text="Section Two", is_heading=True),
        TextBlock(text="second body"),
    )

    chunks = HeadingAwareChunker().chunk(doc, {})

    second = next(c for c in chunks if c["parent_section_id"] == "Section Two")
    assert "a29" not in second["text"]


def test_heading_aware_collects_bboxes_from_multiple_blocks():
    doc = block_doc(
        TextBlock(text="block one", page_no=1, bbox=(1, 2, 3, 4)),
        TextBlock(text="block two", page_no=1, bbox=(5, 6, 7, 8)),
    )
    chunks = HeadingAwareChunker().chunk(doc, {}, chunk_size=200)
    assert len(chunks) == 1
    assert chunks[0]["bboxes"] == [(1, 2, 3, 4), (5, 6, 7, 8)]


# --- page provenance ----------------------------------------------------


def test_page_no_comes_from_the_block_the_chunk_started_on():
    doc = block_doc(
        TextBlock(text="Intro", page_no=7, is_heading=True),
        TextBlock(text="body text on page seven", page_no=7),
    )

    chunks = HeadingAwareChunker().chunk(doc, {})

    assert chunks[0]["page_no"] == 7


def test_page_no_is_populated_even_when_a_block_spans_several_chunks():
    """A non-carrying flush clears the page, but mid-block there is still a
    known page to re-seed from - the remainder must not fall through with
    page_no=None, or its citation resolves to nothing."""
    long_block = " ".join(f"w{i}" for i in range(900))
    doc = block_doc(
        TextBlock(text="[TABLE:t1]", page_no=2),
        TextBlock(text=long_block, page_no=2),
    )

    chunks = HeadingAwareChunker().chunk(doc, {"t1": "summary"}, chunk_size=200, chunk_overlap=50)

    assert len(chunks) > 2
    assert all(c["page_no"] == 2 for c in chunks)


# --- guardrails ---------------------------------------------------------


@pytest.mark.parametrize("chunker", [FallbackChunker(), HeadingAwareChunker()])
def test_overlap_not_smaller_than_size_is_rejected(chunker):
    with pytest.raises(ValueError):
        chunker.chunk(flat_doc("some text"), {}, chunk_size=100, chunk_overlap=100)


@pytest.mark.parametrize("chunker", [FallbackChunker(), HeadingAwareChunker()])
def test_empty_document_produces_no_chunks(chunker):
    assert chunker.chunk(ParsedDocument(text="", text_blocks=[]), {}) == []
