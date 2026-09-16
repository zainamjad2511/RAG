import json
import sqlite3
from pathlib import Path

from app.providers.tablestore.base import TableRecord, TableStore

SCHEMA = """
CREATE TABLE IF NOT EXISTS tables (
    id TEXT PRIMARY KEY,
    doc_id TEXT NOT NULL,
    markdown TEXT NOT NULL,
    summary TEXT NOT NULL,
    page_no INTEGER,
    bbox TEXT,
    created_at TEXT NOT NULL DEFAULT (datetime('now'))
);
"""


class SQLiteTableStore(TableStore):
    def __init__(self, db_path: str = "./data/agentic_rag.db") -> None:
        Path(db_path).parent.mkdir(parents=True, exist_ok=True)
        self._conn = sqlite3.connect(db_path, check_same_thread=False)
        self._conn.executescript(SCHEMA)
        try:
            self._conn.execute("ALTER TABLE tables ADD COLUMN bbox TEXT")
        except sqlite3.OperationalError:
            pass
        self._conn.commit()

    def save(self, table: TableRecord) -> None:
        self._conn.execute(
            "INSERT OR REPLACE INTO tables (id, doc_id, markdown, summary, page_no, bbox) VALUES (?, ?, ?, ?, ?, ?)",
            (table.id, table.doc_id, table.markdown, table.summary, table.page_no, json.dumps(table.bbox) if table.bbox else None),
        )
        self._conn.commit()

    def delete_by_doc(self, doc_id: str) -> None:
        self._conn.execute("DELETE FROM tables WHERE doc_id = ?", (doc_id,))
        self._conn.commit()

    def get(self, table_id: str) -> TableRecord | None:
        row = self._conn.execute(
            "SELECT id, doc_id, markdown, summary, page_no, bbox FROM tables WHERE id = ?", (table_id,)
        ).fetchone()
        if row is None:
            return None
        bbox_val = json.loads(row[5]) if row[5] else None
        return TableRecord(id=row[0], doc_id=row[1], markdown=row[2], summary=row[3], page_no=row[4], bbox=bbox_val)
