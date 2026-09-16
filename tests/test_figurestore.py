import sqlite3
import pytest
from app.providers.figurestore.base import FigureRecord
from app.providers.figurestore.sqlite_store import SQLiteFigureStore

def test_sqlite_round_trip_for_figure(tmp_path):
    db_path = str(tmp_path / "figures.db")
    s = SQLiteFigureStore(db_path=db_path)
    f = FigureRecord(
        id="f1",
        doc_id="d1",
        image=b"imagebytes",
        mime_type="image/png",
        caption="A figure",
        transcript="some text",
        page_no=2,
        bbox=(10.0, 20.0, 30.0, 40.0)
    )
    s.save(f)
    
    fetched = s.get("f1")
    assert fetched is not None
    assert fetched.id == "f1"
    assert fetched.doc_id == "d1"
    assert fetched.image == b"imagebytes"
    assert fetched.mime_type == "image/png"
    assert fetched.caption == "A figure"
    assert fetched.transcript == "some text"
    assert fetched.page_no == 2
    assert fetched.bbox == [10.0, 20.0, 30.0, 40.0]

def test_migration_idempotency_for_figure(tmp_path):
    db_path = str(tmp_path / "figures.db")
    SQLiteFigureStore(db_path=db_path)
    SQLiteFigureStore(db_path=db_path)
