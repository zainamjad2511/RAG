"""Citation resolution tests.

The rule this enforces: [N] markers are read out of the model's own response
and resolved against the sources list - never the other way around. A number
the model invents resolves to nothing and is dropped, so a citation can never
point at a document that wasn't in the prompt.
"""

from app.graph.nodes.generator import _resolve_citations


def source(index: int, filename="benefits_guide.pdf", page=32) -> dict:
    return {"index": index, "source_filename": filename, "doc_title": "Benefits", "page_no": page}


SOURCES = [source(1, page=32), source(2, page=33), source(3, "valve.pdf", 7)]


def test_a_single_marker_resolves():
    citations = _resolve_citations("Employees accrue 192 hours [1].", SOURCES)

    assert [c["page_no"] for c in citations] == [32]


def test_several_markers_resolve_in_order_of_appearance():
    citations = _resolve_citations("First [2], then [1].", SOURCES)

    assert [c["page_no"] for c in citations] == [33, 32]


def test_comma_separated_form_resolves_to_each_number():
    citations = _resolve_citations("Both of these [1,3] agree.", SOURCES)

    assert [c["source_filename"] for c in citations] == ["benefits_guide.pdf", "valve.pdf"]


def test_comma_separated_form_tolerates_spaces():
    citations = _resolve_citations("See [1, 3].", SOURCES)

    assert len(citations) == 2


# --- never invent a source ----------------------------------------------


def test_an_out_of_range_number_is_dropped():
    """The model citing [9] when only 3 excerpts were shown must produce no
    citation at all, not a guess."""
    citations = _resolve_citations("As shown [9].", SOURCES)

    assert citations == []


def test_valid_markers_survive_alongside_an_invalid_one():
    citations = _resolve_citations("Here [1] and also [9].", SOURCES)

    assert [c["page_no"] for c in citations] == [32]


def test_zero_is_not_a_valid_marker():
    assert _resolve_citations("See [0].", SOURCES) == []


def test_no_markers_yields_no_citations():
    assert _resolve_citations("I don't have enough information.", SOURCES) == []


def test_no_sources_yields_no_citations():
    assert _resolve_citations("Confidently citing [1].", []) == []


# --- dedup by real source, not by marker --------------------------------


def test_the_same_marker_twice_appears_once():
    citations = _resolve_citations("First [1]. Again [1].", SOURCES)

    assert len(citations) == 1


def test_two_excerpts_from_one_page_collapse_to_one_citation():
    """Dedup is by (filename, page_no), not raw index - one source cited from
    two different excerpts is still one source to show the user."""
    sources = [source(1, page=32), source(2, page=32)]

    citations = _resolve_citations("Here [1] and here [2].", sources)

    assert len(citations) == 1


def test_same_page_number_in_different_files_stays_distinct():
    sources = [source(1, "a.pdf", 5), source(2, "b.pdf", 5)]

    citations = _resolve_citations("From [1] and [2].", sources)

    assert len(citations) == 2


# --- don't mistake other bracketed text for a citation ------------------


def test_non_numeric_brackets_are_ignored():
    assert _resolve_citations("A list [see below] of things.", SOURCES) == []


def test_markers_are_found_mid_sentence_and_next_to_punctuation():
    citations = _resolve_citations("The rate[2]is stated there.", SOURCES)

    assert [c["page_no"] for c in citations] == [33]
