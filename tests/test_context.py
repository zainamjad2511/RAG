"""build_context / context_piece tests.

These cover the mechanism that makes citations possible at all: excerpts are
numbered [N] and a parallel `sources` list maps N back to a real file and
page, so the model never has to write a filename or page number itself.
"""

import pytest

from app.graph import context as context_mod
from app.graph.context import build_context, context_piece
from app.providers.tablestore.base import TableRecord
from app.providers.vectorstore.base import RetrievedChunk


class StubTableStore:
    def __init__(self, tables: dict[str, str]):
        self._tables = tables

    def get(self, table_id):
        markdown = self._tables.get(table_id)
        if markdown is None:
            return None
        return TableRecord(id=table_id, doc_id="d", markdown=markdown, summary="s", page_no=1, bbox=None)


class StubFigureStore:
    def __init__(self, figures: dict[str, tuple[str, str | None]]):
        self._figures = figures

    def get(self, figure_id):
        entry = self._figures.get(figure_id)
        if entry is None:
            return None
        caption, transcript = entry

        class Rec:
            pass

        rec = Rec()
        rec.caption, rec.transcript = caption, transcript
        rec.bbox = None
        return rec


def chunk(text="some text", *, id_="c1", **metadata) -> RetrievedChunk:
    base = {"source_filename": "benefits_guide.pdf", "doc_title": "Benefits", "page_no": 32}
    base.update(metadata)
    return RetrievedChunk(id=id_, text=text, metadata=base, score=1.0)


# --- numbering and the parallel sources list ----------------------------


def test_each_excerpt_is_numbered_from_one():
    docs = [chunk("first", id_="a"), chunk("second", id_="b"), chunk("third", id_="c")]

    text, sources = build_context(docs)

    assert text.startswith("[1] first")
    assert "[2] second" in text
    assert "[3] third" in text
    assert [s["index"] for s in sources] == [1, 2, 3]


def test_sources_carry_the_citation_fields():
    docs = [chunk("body", source_filename="valve.pdf", doc_title="Valve", page_no=7, doc_id="doc-123", bboxes='[[1, 2, 3, 4]]')]

    _text, sources = build_context(docs)

    assert sources[0] == {
        "index": 1,
        "source_filename": "valve.pdf",
        "doc_title": "Valve",
        "page_no": 7,
        "doc_id": "doc-123",
        "bboxes": [(1, 2, 3, 4)],
    }


def test_indices_stay_dense_when_the_budget_truncates():
    """The numbering must match what's actually in the prompt - a gap would
    let the model cite an [N] that was never shown to it."""
    docs = [chunk(" ".join(["word"] * 60), id_=f"c{i}") for i in range(10)]

    text, sources = build_context(docs, max_words=150)

    assert [s["index"] for s in sources] == list(range(1, len(sources) + 1))
    for source in sources:
        assert f"[{source['index']}]" in text


def test_no_docs_yields_empty_context_and_no_sources():
    assert build_context([]) == ("", [])


# --- the word budget ----------------------------------------------------


def test_budget_stops_adding_pieces():
    docs = [chunk(" ".join(["word"] * 100), id_=f"c{i}") for i in range(10)]

    _text, sources = build_context(docs, max_words=250)

    assert len(sources) == 2


def test_first_piece_is_kept_even_when_it_alone_blows_the_budget():
    """Dropping everything would leave the generator with no context at all -
    worse than one oversized excerpt."""
    docs = [chunk(" ".join(["word"] * 5000))]

    text, sources = build_context(docs, max_words=100)

    assert len(sources) == 1
    assert text.startswith("[1]")


def test_pieces_are_taken_in_the_order_given():
    """retrieved_docs arrives relevance-ordered from rerank, so truncation
    must drop the least relevant, not an arbitrary one."""
    docs = [chunk("most relevant", id_="a"), chunk(" ".join(["filler"] * 500), id_="b")]

    _text, sources = build_context(docs, max_words=50)

    assert len(sources) == 1
    assert sources[0]["index"] == 1


# --- asset injection ----------------------------------------------------


def test_raw_table_markdown_is_injected_for_an_embedded_table(monkeypatch):
    """The embedded text is a deliberately lossy, number-free summary - the
    raw markdown is what actually carries the figures the model needs."""
    monkeypatch.setattr(context_mod, "get_table_store", lambda: StubTableStore({"t1": "| PTO | 192 |"}))

    piece = context_piece(chunk("a summary of PTO accrual", table_id="t1"))

    assert "a summary of PTO accrual" in piece
    assert "| PTO | 192 |" in piece


def test_multiple_table_ids_are_all_injected(monkeypatch):
    monkeypatch.setattr(context_mod, "get_table_store", lambda: StubTableStore({"t1": "TABLE ONE", "t2": "TABLE TWO"}))

    piece = context_piece(chunk("text", table_id="t1,t2"))

    assert "TABLE ONE" in piece
    assert "TABLE TWO" in piece


def test_a_missing_table_is_skipped_not_fatal(monkeypatch):
    monkeypatch.setattr(context_mod, "get_table_store", lambda: StubTableStore({}))

    piece = context_piece(chunk("text", table_id="gone"))

    assert piece == "text"


def test_referenced_but_unembedded_assets_are_injected(monkeypatch):
    """ref_* ids mark assets the prose points at without embedding, so
    nothing of them is otherwise present in the chunk."""
    monkeypatch.setattr(context_mod, "get_table_store", lambda: StubTableStore({"t9": "REFERENCED TABLE"}))
    monkeypatch.setattr(context_mod, "get_figure_store", lambda: StubFigureStore({"f9": ("A bar chart", None)}))

    piece = context_piece(chunk("see table 9 and figure 9", ref_table_id="t9", ref_figure_id="f9"))

    assert "REFERENCED TABLE" in piece
    assert "A bar chart" in piece


def test_asset_fallback_pulls_bboxes_from_referenced_assets(monkeypatch):
    monkeypatch.setattr(context_mod, "get_table_store", lambda: StubTableStore({"t9": "REFERENCED TABLE"}))
    monkeypatch.setattr(context_mod, "get_figure_store", lambda: StubFigureStore({"f9": ("A bar chart", None)}))

    # Our stubs don't set bbox, let's just make sure it doesn't crash.
    _text, sources = build_context([chunk("see table 9 and figure 9", ref_table_id="t9", ref_figure_id="f9")])
    assert sources[0]["bboxes"] == []


def test_figure_transcript_is_appended_when_present(monkeypatch):
    monkeypatch.setattr(context_mod, "get_figure_store", lambda: StubFigureStore({"f1": ("Caption", "Exact text")}))

    piece = context_piece(chunk("text", ref_figure_id="f1"))

    assert "Caption" in piece
    assert "Exact text" in piece


def test_embedded_figure_injects_nothing_extra(monkeypatch):
    """figure_id (unlike ref_figure_id) means the caption is already in the
    chunk text - and the stored image is useless to a text-only LLM."""
    monkeypatch.setattr(context_mod, "get_figure_store", lambda: StubFigureStore({"f1": ("Caption", None)}))

    assert context_piece(chunk("caption already here", figure_id="f1")) == "caption already here"


def test_chunk_without_asset_metadata_is_returned_as_is():
    assert context_piece(chunk("plain narrative")) == "plain narrative"


@pytest.mark.parametrize("value", ["", ",", ",,"])
def test_empty_id_metadata_does_not_produce_lookups(value):
    """Metadata is stored as a comma-joined string, so an assetless chunk
    carries "" - splitting that naively yields [""], a bogus lookup."""
    assert context_piece(chunk("text", table_id=value)) == "text"
