"""Store tests, focused on delete_by_doc.

Chunk ids are positional ({doc_id}-{i}), so upsert alone doesn't make
re-ingestion idempotent: a run producing fewer chunks than the last leaves the
difference orphaned and still retrievable. delete_by_doc is what closes that.

ChromaStore isn't covered here - it needs a real on-disk client, and its
delete is a single passthrough to Chroma's own `where` filter. The BM25 store
owns real list-filtering logic, so that's where the risk is.
"""

from app.providers.keyword.bm25_store import BM25KeywordStore
from app.providers.tablestore.base import TableRecord
from app.providers.tablestore.sqlite_store import SQLiteTableStore
from app.providers.vectorstore.base import Chunk


def chunk(id_: str, doc_id: str, text: str = "some text") -> Chunk:
    return Chunk(id=id_, text=text, embedding=[0.1], metadata={"doc_id": doc_id})


def store(tmp_path) -> BM25KeywordStore:
    return BM25KeywordStore(persist_path=str(tmp_path / "bm25.pkl"))


# --- BM25 keyword store -------------------------------------------------


def test_delete_removes_only_the_named_document(tmp_path):
    s = store(tmp_path)
    s.upsert([chunk("a-0", "a", "alpha"), chunk("a-1", "a", "alpha"), chunk("b-0", "b", "beta")])

    s.delete_by_doc("a")

    remaining = {c.id for c in s.query("alpha beta", top_k=10)}
    assert remaining == {"b-0"}


def test_deleting_an_absent_document_is_a_no_op(tmp_path):
    s = store(tmp_path)
    s.upsert([chunk("a-0", "a")])

    s.delete_by_doc("nonexistent")

    assert len(s.query("some text", top_k=10)) == 1


def test_delete_survives_a_reload_from_disk(tmp_path):
    path = str(tmp_path / "bm25.pkl")
    s = BM25KeywordStore(persist_path=path)
    s.upsert([chunk("a-0", "a"), chunk("b-0", "b")])
    s.delete_by_doc("a")

    reloaded = BM25KeywordStore(persist_path=path)

    assert {c.id for c in reloaded.query("some text", top_k=10)} == {"b-0"}


def test_deleting_everything_leaves_a_queryable_empty_store(tmp_path):
    """Querying an emptied index must return [] rather than raising - an
    empty candidate list is a case the graph now handles."""
    s = store(tmp_path)
    s.upsert([chunk("a-0", "a")])

    s.delete_by_doc("a")

    assert s.query("anything", top_k=5) == []


def test_shrinking_reingest_leaves_no_orphans(tmp_path):
    """The exact scenario delete_by_doc exists for: a chunker change makes
    the document produce 2 chunks where it used to produce 4."""
    s = store(tmp_path)
    s.upsert([chunk(f"a-{i}", "a") for i in range(4)])

    s.delete_by_doc("a")
    s.upsert([chunk(f"a-{i}", "a") for i in range(2)])

    assert {c.id for c in s.query("some text", top_k=10)} == {"a-0", "a-1"}


def test_upsert_updates_text_in_place(tmp_path):
    s = store(tmp_path)
    s.upsert([chunk("a-0", "a", "original wording")])

    s.upsert([chunk("a-0", "a", "revised wording")])

    results = s.query("wording", top_k=10)
    assert len(results) == 1
    assert results[0].text == "revised wording"


# --- SQLite table store -------------------------------------------------


def record(id_: str, doc_id: str) -> TableRecord:
    return TableRecord(id=id_, doc_id=doc_id, markdown="| a |", summary="s", page_no=1)


def test_table_delete_removes_only_the_named_document(tmp_path):
    s = SQLiteTableStore(db_path=str(tmp_path / "t.db"))
    s.save(record("a-table-0", "a"))
    s.save(record("b-table-0", "b"))

    s.delete_by_doc("a")

    assert s.get("a-table-0") is None
    assert s.get("b-table-0") is not None


def test_table_save_is_an_upsert(tmp_path):
    s = SQLiteTableStore(db_path=str(tmp_path / "t.db"))
    s.save(record("a-table-0", "a"))

    s.save(TableRecord(id="a-table-0", doc_id="a", markdown="| updated |", summary="s2", page_no=9))

    stored = s.get("a-table-0")
    assert stored.markdown == "| updated |"
    assert stored.page_no == 9


def test_getting_an_absent_table_returns_none(tmp_path):
    s = SQLiteTableStore(db_path=str(tmp_path / "t.db"))

    assert s.get("nope") is None
