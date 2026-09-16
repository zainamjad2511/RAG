import json
import sqlite3
from pathlib import Path

from app.providers.figurestore.base import FigureRecord, FigureStore

SCHEMA = """
CREATE TABLE IF NOT EXISTS figures (
    id TEXT PRIMARY KEY,
    doc_id TEXT NOT NULL,
    image BLOB NOT NULL,
    mime_type TEXT NOT NULL,
    caption TEXT NOT NULL,
    transcript TEXT,
    page_no INTEGER,
    bbox TEXT,
    created_at TEXT NOT NULL DEFAULT (datetime('now'))
);
"""


class SQLiteFigureStore(FigureStore):
    def __init__(self, db_path: str = "./data/agentic_rag.db") -> None:
        Path(db_path).parent.mkdir(parents=True, exist_ok=True)
        self._conn = sqlite3.connect(db_path, check_same_thread=False)
        self._conn.executescript(SCHEMA)
        try:
            self._conn.execute("ALTER TABLE figures ADD COLUMN bbox TEXT")
        except sqlite3.OperationalError:
            pass
        self._conn.commit()

    def save(self, figure: FigureRecord) -> None:
        self._conn.execute(
            "INSERT OR REPLACE INTO figures (id, doc_id, image, mime_type, caption, transcript, page_no, bbox) "
            "VALUES (?, ?, ?, ?, ?, ?, ?, ?)",
            (
                figure.id,
                figure.doc_id,
                figure.image,
                figure.mime_type,
                figure.caption,
                figure.transcript,
                figure.page_no,
                json.dumps(figure.bbox) if figure.bbox else None,
            ),
        )
        self._conn.commit()

    def delete_by_doc(self, doc_id: str) -> None:
        self._conn.execute("DELETE FROM figures WHERE doc_id = ?", (doc_id,))
        self._conn.commit()

    def get(self, figure_id: str) -> FigureRecord | None:
        row = self._conn.execute(
            "SELECT id, doc_id, image, mime_type, caption, transcript, page_no, bbox FROM figures WHERE id = ?",
            (figure_id,),
        ).fetchone()
        if row is None:
            return None
        bbox_val = json.loads(row[7]) if row[7] else None
        return FigureRecord(
            id=row[0], doc_id=row[1], image=row[2], mime_type=row[3], caption=row[4], transcript=row[5], page_no=row[6], bbox=bbox_val
        )
