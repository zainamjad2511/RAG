"""Corpus summary tests.

The summary is what tells the orchestrator which topics the library actually
covers, so a question about an ingested document isn't mistaken for general
knowledge. It's derived from the vector store rather than hand-maintained,
so it can't drift out of sync with what's ingested.
"""

import pytest

from app.graph import corpus as corpus_mod
from app.graph.corpus import NO_DOCUMENTS, corpus_summary, reset_cache


class StubStore:
    def __init__(self, documents, raises=False):
        self._documents = documents
        self._raises = raises
        self.calls = 0

    def list_documents(self):
        self.calls += 1
        if self._raises:
            raise RuntimeError("store unavailable")
        return self._documents


def doc(doc_id, title=None, filename=None, chunks=1, summary=None):
    return {
        "doc_id": doc_id,
        "doc_title": title,
        "source_filename": filename,
        "doc_summary": summary,
        "chunk_count": chunks,
    }


@pytest.fixture(autouse=True)
def _clear_cache():
    reset_cache()
    yield
    reset_cache()


@pytest.fixture
def no_description(monkeypatch):
    monkeypatch.setattr(corpus_mod.settings, "corpus_description", None)


def install(monkeypatch, store):
    monkeypatch.setattr(corpus_mod, "get_vector_store", lambda: store)
    return store


# --- content ------------------------------------------------------------


def test_titles_are_listed(monkeypatch, no_description):
    install(monkeypatch, StubStore([
        doc("valve", "Valve Employee Handbook", "valve_employee_handbook.pdf"),
        doc("benefits", "SSM Health Benefits Guide", "benefits_guide.pdf"),
    ]))

    summary = corpus_summary()

    assert "Valve Employee Handbook" in summary
    assert "SSM Health Benefits Guide" in summary
    assert "2 document(s)" in summary


def test_filename_is_shown_alongside_the_title(monkeypatch, no_description):
    install(monkeypatch, StubStore([doc("d", "Employee Handbook", "handbook.pdf")]))

    assert "handbook.pdf" in corpus_summary()


def test_filename_stands_in_for_a_missing_title(monkeypatch, no_description):
    install(monkeypatch, StubStore([doc("d", None, "handbook.pdf")]))

    assert "handbook.pdf" in corpus_summary()


def test_doc_id_is_the_last_resort(monkeypatch, no_description):
    install(monkeypatch, StubStore([doc("only-an-id", None, None)]))

    assert "only-an-id" in corpus_summary()


def test_per_document_summary_is_included_when_present(monkeypatch, no_description):
    install(monkeypatch, StubStore([
        doc("d", "Employee Handbook", "handbook.pdf", summary="Covers PTO, benefits, and conduct policies."),
    ]))

    assert "Covers PTO, benefits, and conduct policies." in corpus_summary()


def test_missing_per_document_summary_is_silently_omitted(monkeypatch, no_description):
    """Documents ingested before doc_summary existed, or where generation
    failed, must not show a blank/None line - just no extra line at all."""
    install(monkeypatch, StubStore([doc("d", "Employee Handbook", "handbook.pdf", summary=None)]))

    summary = corpus_summary()

    assert "None" not in summary
    assert "Employee Handbook" in summary


def test_operator_description_is_appended(monkeypatch):
    install(monkeypatch, StubStore([doc("d", "Handbook", "h.pdf")]))
    monkeypatch.setattr(corpus_mod.settings, "corpus_description", "HR policy: leave, benefits, conduct.")

    summary = corpus_summary()

    assert "HR policy: leave, benefits, conduct." in summary
    assert "Handbook" in summary


def test_empty_library_says_so(monkeypatch, no_description):
    install(monkeypatch, StubStore([]))

    assert corpus_summary() == NO_DOCUMENTS


# --- resilience ---------------------------------------------------------


def test_an_unreachable_store_degrades_instead_of_raising(monkeypatch, no_description):
    """A summary is context, not content - failing to build one must never
    fail the request. Retrieval still runs and decides on its own."""
    install(monkeypatch, StubStore([], raises=True))

    assert corpus_summary() == NO_DOCUMENTS


# --- caching ------------------------------------------------------------


def test_repeated_calls_hit_the_cache(monkeypatch, no_description):
    """This runs on every routed message; it must not re-scan the store each
    time."""
    store = install(monkeypatch, StubStore([doc("d", "Handbook", "h.pdf")]))

    corpus_summary()
    corpus_summary()
    corpus_summary()

    assert store.calls == 1


def test_force_refresh_bypasses_the_cache(monkeypatch, no_description):
    store = install(monkeypatch, StubStore([doc("d", "Handbook", "h.pdf")]))

    corpus_summary()
    corpus_summary(force_refresh=True)

    assert store.calls == 2


def test_reset_cache_forces_a_rebuild(monkeypatch, no_description):
    store = install(monkeypatch, StubStore([doc("d", "Handbook", "h.pdf")]))

    corpus_summary()
    reset_cache()
    corpus_summary()

    assert store.calls == 2


def test_cache_expires_after_the_ttl(monkeypatch, no_description):
    store = install(monkeypatch, StubStore([doc("d", "Handbook", "h.pdf")]))
    clock = {"t": 1000.0}
    monkeypatch.setattr(corpus_mod.time, "monotonic", lambda: clock["t"])

    corpus_summary()
    clock["t"] += corpus_mod._CACHE_TTL_S + 1
    corpus_summary()

    assert store.calls == 2
