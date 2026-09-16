import sqlite3
import pytest
from app.providers.tablestore.base import TableRecord
from app.providers.tablestore.sqlite_store import SQLiteTableStore

def test_sqlite_round_trip_for_table(tmp_path):
    db_path = str(tmp_path / "tables.db")
    s = SQLiteTableStore(db_path=db_path)
    t = TableRecord(
        id="t1",
        doc_id="d1",
        markdown="| A | B |",
        summary="summary",
        page_no=1,
        bbox=(10.0, 20.0, 30.0, 40.0)
    )
    s.save(t)
    
    fetched = s.get("t1")
    assert fetched is not None
    assert fetched.id == "t1"
    assert fetched.doc_id == "d1"
    assert fetched.markdown == "| A | B |"
    assert fetched.summary == "summary"
    assert fetched.page_no == 1
    assert fetched.bbox == [10.0, 20.0, 30.0, 40.0]  # JSON decodes tuples to lists

def test_migration_idempotency_for_table(tmp_path):
    db_path = str(tmp_path / "tables.db")
    SQLiteTableStore(db_path=db_path)
    SQLiteTableStore(db_path=db_path)
