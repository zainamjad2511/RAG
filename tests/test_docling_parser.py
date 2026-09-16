"""Parser-helper tests.

Deliberately no real Docling conversion here - that takes minutes per PDF.
`_caption_text` and `_provenance` are plain functions over duck-typed inputs
precisely so they can be exercised against stubs.
"""

from docling_core.types.doc.document import RefItem

from app.providers.documentparser.docling_parser import _caption_text, _provenance


class StubItem:
    """Mimics a TableItem/PictureItem's caption surface: `captions` holds
    RefItems (pointers, not text) and `caption_text(doc)` is what resolves
    them against the document."""

    def __init__(self, caption: str, captions=None):
        self._caption = caption
        self.captions = captions if captions is not None else [RefItem(cref="#/texts/0")]

    def caption_text(self, doc):
        return self._caption


# --- regression: captions were never actually read ----------------------


def test_refitems_carry_no_text_attribute():
    """Pins the fact the old implementation got wrong. It filtered
    `item.captions` with `hasattr(c, "text")`, but a RefItem's only field is
    `cref` - so the filter matched nothing and every asset came back
    uncaptioned, sending all 97 assets in the demo corpus to an LLM or vision
    call regardless of whether the PDF already captioned them."""
    ref = RefItem(cref="#/texts/0")

    assert not hasattr(ref, "text")
    assert [c for c in [ref] if hasattr(c, "text")] == []


def test_caption_is_read_through_caption_text():
    item = StubItem("Table 3: Dental premiums by plan tier")

    assert _caption_text(item, doc=object()) == "Table 3: Dental premiums by plan tier"


def test_caption_is_read_even_though_captions_holds_refitems():
    """The presence of RefItems must not stop resolution - that was the bug."""
    item = StubItem("A real caption", captions=[RefItem(cref="#/texts/4")])

    assert _caption_text(item, doc=object()) == "A real caption"


# --- absence and failure are reported as None, never as "" --------------


def test_missing_caption_is_none():
    assert _caption_text(StubItem(""), doc=object()) is None


def test_whitespace_only_caption_is_none():
    assert _caption_text(StubItem("   \n  "), doc=object()) is None


def test_none_caption_is_none():
    assert _caption_text(StubItem(None), doc=object()) is None


def test_caption_is_stripped():
    assert _caption_text(StubItem("  Figure 2-2  "), doc=object()) == "Figure 2-2"


def test_a_raising_item_does_not_fail_the_parse():
    """A caption is supplementary data - a Docling schema change must not be
    able to take down a whole document parse over it."""

    class Exploding:
        def caption_text(self, doc):
            raise AttributeError("schema changed")

    assert _caption_text(Exploding(), doc=object()) is None


def test_item_without_caption_text_at_all_is_none():
    assert _caption_text(object(), doc=object()) is None


# --- provenance stays defensive too -------------------------------------


def test_provenance_of_an_item_with_no_prov():
    assert _provenance(object()) == (None, None)


def test_provenance_reads_page_and_bbox():
    class Bbox:
        l, t, r, b = 1.0, 2.0, 3.0, 4.0

    class Prov:
        page_no = 32
        bbox = Bbox()

    class Item:
        prov = [Prov()]

    assert _provenance(Item()) == (32, (1.0, 2.0, 3.0, 4.0))


def test_provenance_survives_a_bbox_without_the_expected_fields():
    class Prov:
        page_no = 7
        bbox = object()

    class Item:
        prov = [Prov()]

    assert _provenance(Item()) == (7, None)


# --- footnote text extraction ---------------------------------------------

class MockResolvedText:
    def __init__(self, text):
        self.text = text

class MockRefItem:
    def __init__(self, text):
        self._text = text
    def resolve(self, doc):
        return MockResolvedText(self._text)

def test_footnote_text_extracts_and_joins_resolved_refitems():
    class ItemWithFootnotes:
        footnotes = [MockRefItem("First footnote."), MockRefItem("Second footnote.")]
        
    from app.providers.documentparser.docling_parser import _footnote_text
    result = _footnote_text(ItemWithFootnotes(), doc=object())
    assert result == "\n\nFootnote: First footnote.\nSecond footnote."

def test_footnote_text_returns_none_if_no_footnotes_attr():
    from app.providers.documentparser.docling_parser import _footnote_text
    assert _footnote_text(object(), doc=object()) is None

def test_footnote_text_returns_none_if_footnotes_empty():
    class ItemEmpty:
        footnotes = []
    from app.providers.documentparser.docling_parser import _footnote_text
    assert _footnote_text(ItemEmpty(), doc=object()) is None

def test_footnote_text_survives_resolve_failure():
    class BrokenRefItem:
        def resolve(self, doc):
            raise RuntimeError("resolution failed")
            
    class ItemBroken:
        footnotes = [BrokenRefItem()]
    from app.providers.documentparser.docling_parser import _footnote_text
    assert _footnote_text(ItemBroken(), doc=object()) is None


# --- text block bbox capture ----------------------------------------------

def test_process_text_item_captures_bbox():
    from app.providers.documentparser.docling_parser import DoclingPdfParser
    parser = DoclingPdfParser()
    
    class Bbox:
        l, t, r, b = 1.0, 2.0, 3.0, 4.0
        
    class Prov:
        page_no = 32
        bbox = Bbox()

    class DummyTextItem:
        text = "Hello world"
        prov = [Prov()]

    text_blocks = []
    parser._process_text_item(DummyTextItem(), text_blocks)
    
    assert len(text_blocks) == 1
    assert text_blocks[0].text == "Hello world"
    assert text_blocks[0].page_no == 32
    assert text_blocks[0].bbox == (1.0, 2.0, 3.0, 4.0)
    assert not text_blocks[0].is_heading

def test_process_section_header_item_captures_bbox():
    from app.providers.documentparser.docling_parser import DoclingPdfParser
    parser = DoclingPdfParser()
    
    class Bbox:
        l, t, r, b = 10.0, 20.0, 30.0, 40.0
        
    class Prov:
        page_no = 5
        bbox = Bbox()

    class DummySectionHeaderItem:
        text = "My Heading"
        prov = [Prov()]

    text_blocks = []
    parser._process_section_header_item(DummySectionHeaderItem(), text_blocks)
    
    assert len(text_blocks) == 1
    assert text_blocks[0].text == "My Heading"
    assert text_blocks[0].page_no == 5
    assert text_blocks[0].bbox == (10.0, 20.0, 30.0, 40.0)
    assert text_blocks[0].is_heading
