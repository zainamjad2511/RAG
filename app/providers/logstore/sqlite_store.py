import sqlite3
from pathlib import Path

from app.graph.state import Message
from app.providers.logstore.base import LogStore, RequestLog

SCHEMA = """
CREATE TABLE IF NOT EXISTS messages (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    session_id TEXT NOT NULL,
    role TEXT NOT NULL,
    content TEXT NOT NULL,
    created_at TEXT NOT NULL DEFAULT (datetime('now'))
);
CREATE INDEX IF NOT EXISTS idx_messages_session ON messages(session_id);

CREATE TABLE IF NOT EXISTS request_logs (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    session_id TEXT NOT NULL,
    query TEXT NOT NULL,
    rewritten_query TEXT,
    used_rag INTEGER NOT NULL,
    retry_count INTEGER NOT NULL,
    chunks_retrieved INTEGER NOT NULL,
    retrieval_ms REAL NOT NULL,
    generation_ms REAL NOT NULL,
    total_ms REAL NOT NULL,
    prompt_tokens INTEGER NOT NULL,
    completion_tokens INTEGER NOT NULL,
    hit_fallback INTEGER NOT NULL,
    created_at TEXT NOT NULL DEFAULT (datetime('now'))
);
"""

_TITLE_MAX_CHARS = 50


def _truncate_title(text: str | None) -> str:
    """Collapse whitespace/newlines (a question can span lines) and cap at
    _TITLE_MAX_CHARS - a sidebar row has no room for a multi-line question."""
    if not text:
        return "New conversation"
    collapsed = " ".join(text.split())
    if len(collapsed) <= _TITLE_MAX_CHARS:
        return collapsed
    return collapsed[:_TITLE_MAX_CHARS].rstrip() + "..."


class SQLiteLogStore(LogStore):
    def __init__(self, db_path: str = "./data/agentic_rag.db") -> None:
        Path(db_path).parent.mkdir(parents=True, exist_ok=True)
        # check_same_thread=False: FastAPI can serve a session's requests from
        # different threads/event-loop turns; sqlite3 connections default to
        # single-thread-only, so this is required for correctness here, not
        # just convenience.
        self._conn = sqlite3.connect(db_path, check_same_thread=False)
        self._conn.executescript(SCHEMA)
        self._conn.commit()

    def add_message(self, session_id: str, role: str, content: str) -> None:
        self._conn.execute(
            "INSERT INTO messages (session_id, role, content) VALUES (?, ?, ?)",
            (session_id, role, content),
        )
        self._conn.commit()

    def get_history(self, session_id: str, limit: int = 10) -> list[Message]:
        rows = self._conn.execute(
            "SELECT role, content FROM messages WHERE session_id = ? ORDER BY id DESC LIMIT ?",
            (session_id, limit),
        ).fetchall()
        return [Message(role=role, content=content) for role, content in reversed(rows)]

    def log_request(self, log: RequestLog) -> None:
        self._conn.execute(
            """
            INSERT INTO request_logs (
                session_id, query, rewritten_query, used_rag, retry_count,
                chunks_retrieved, retrieval_ms, generation_ms, total_ms,
                prompt_tokens, completion_tokens, hit_fallback
            ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
            """,
            (
                log.session_id,
                log.query,
                log.rewritten_query,
                int(log.used_rag),
                log.retry_count,
                log.chunks_retrieved,
                log.retrieval_ms,
                log.generation_ms,
                log.total_ms,
                log.prompt_tokens,
                log.completion_tokens,
                int(log.hit_fallback),
            ),
        )
        self._conn.commit()

    def list_sessions(self) -> list[dict]:
        # Title = the session's first message (always the user's opening
        # question - add_message() writes "user" before "assistant" for
        # every turn, and `id` gives a reliable insertion order that
        # created_at's one-second resolution can't). A correlated subquery
        # keeps this a derived view over `messages` rather than a second
        # table to keep in sync.
        rows = self._conn.execute(
            """
            SELECT
                m.session_id,
                (SELECT content FROM messages first_msg
                 WHERE first_msg.session_id = m.session_id
                 ORDER BY first_msg.id ASC LIMIT 1) as title,
                max(m.created_at) as last_message_at,
                count(*) as message_count
            FROM messages m
            GROUP BY m.session_id
            ORDER BY last_message_at DESC
            """
        ).fetchall()
        return [
            {
                "session_id": row[0],
                "title": _truncate_title(row[1]),
                "last_message_at": row[2],
                "message_count": row[3],
            }
            for row in rows
        ]

    def delete_session(self, session_id: str) -> None:
        self._conn.execute("DELETE FROM messages WHERE session_id = ?", (session_id,))
        self._conn.execute("DELETE FROM request_logs WHERE session_id = ?", (session_id,))
        self._conn.commit()
