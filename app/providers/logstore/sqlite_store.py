import json
import sqlite3
from datetime import datetime, timezone
from pathlib import Path

from app.graph.state import Message
from app.providers.logstore.base import LogStore, RequestLog


def _now() -> str:
    """Millisecond-precision timestamp, explicit rather than relying on the
    schema's datetime('now') default (1-second resolution) - node_events and
    llm_calls need finer granularity so a request's node events and LLM
    calls can be merged into one correctly-ordered timeline (RequestsView,
    frontend)."""
    return datetime.now(timezone.utc).strftime("%Y-%m-%d %H:%M:%S.%f")[:-3]

SCHEMA = """
CREATE TABLE IF NOT EXISTS messages (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    session_id TEXT NOT NULL,
    role TEXT NOT NULL,
    content TEXT NOT NULL,
    citations_json TEXT,
    created_at TEXT NOT NULL DEFAULT (datetime('now'))
);
CREATE INDEX IF NOT EXISTS idx_messages_session ON messages(session_id);

CREATE TABLE IF NOT EXISTS request_logs (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    request_id TEXT,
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

CREATE TABLE IF NOT EXISTS node_events (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    request_id TEXT NOT NULL,
    node TEXT NOT NULL,
    elapsed_ms REAL NOT NULL,
    update_json TEXT NOT NULL,
    created_at TEXT NOT NULL DEFAULT (datetime('now'))
);
CREATE INDEX IF NOT EXISTS idx_node_events_request ON node_events(request_id);

CREATE TABLE IF NOT EXISTS llm_calls (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    request_id TEXT NOT NULL,
    node TEXT NOT NULL,
    system_prompt TEXT,
    prompt TEXT NOT NULL,
    response TEXT NOT NULL,
    elapsed_ms REAL NOT NULL,
    created_at TEXT NOT NULL DEFAULT (datetime('now'))
);
CREATE INDEX IF NOT EXISTS idx_llm_calls_request ON llm_calls(request_id);

CREATE TABLE IF NOT EXISTS ingestion_warnings (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    doc_id TEXT NOT NULL,
    warning_type TEXT NOT NULL,
    details TEXT,
    created_at TEXT NOT NULL DEFAULT (datetime('now'))
);
CREATE INDEX IF NOT EXISTS idx_ingestion_warnings_doc ON ingestion_warnings(doc_id);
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
        # SQLite has no "ADD COLUMN IF NOT EXISTS" - CREATE TABLE IF NOT
        # EXISTS above is a no-op against a pre-existing DB that predates
        # this column, so add it explicitly and swallow the "duplicate
        # column" error on every later startup once it's already there.
        try:
            self._conn.execute("ALTER TABLE request_logs ADD COLUMN request_id TEXT")
        except sqlite3.OperationalError:
            pass
        try:
            self._conn.execute("ALTER TABLE messages ADD COLUMN citations_json TEXT")
        except sqlite3.OperationalError:
            pass
        self._conn.commit()

    def add_message(self, session_id: str, role: str, content: str, citations: list[dict] | None = None) -> None:
        citations_json = json.dumps(citations) if citations else None
        self._conn.execute(
            "INSERT INTO messages (session_id, role, content, citations_json) VALUES (?, ?, ?, ?)",
            (session_id, role, content, citations_json),
        )
        self._conn.commit()

    def get_history(self, session_id: str, limit: int = 10) -> list[Message]:
        rows = self._conn.execute(
            "SELECT role, content, citations_json FROM messages WHERE session_id = ? ORDER BY id DESC LIMIT ?",
            (session_id, limit),
        ).fetchall()
        
        result = []
        for role, content, citations_json in reversed(rows):
            msg: Message = {"role": role, "content": content}
            if citations_json:
                msg["citations"] = json.loads(citations_json)
            else:
                msg["citations"] = None
            result.append(msg)
        return result

    def log_request(self, log: RequestLog) -> None:
        self._conn.execute(
            """
            INSERT INTO request_logs (
                request_id, session_id, query, rewritten_query, used_rag, retry_count,
                chunks_retrieved, retrieval_ms, generation_ms, total_ms,
                prompt_tokens, completion_tokens, hit_fallback
            ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
            """,
            (
                log.request_id,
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

    _REQUEST_LOG_COLUMNS = (
        "request_id", "session_id", "query", "rewritten_query", "used_rag", "retry_count",
        "chunks_retrieved", "retrieval_ms", "generation_ms", "total_ms",
        "prompt_tokens", "completion_tokens", "hit_fallback", "created_at",
    )

    @classmethod
    def _row_to_request_dict(cls, row: tuple) -> dict:
        d = dict(zip(cls._REQUEST_LOG_COLUMNS, row))
        d["used_rag"] = bool(d["used_rag"])
        d["hit_fallback"] = bool(d["hit_fallback"])
        return d

    def log_node_event(self, request_id: str, node: str, elapsed_ms: float, update: dict) -> None:
        self._conn.execute(
            "INSERT INTO node_events (request_id, node, elapsed_ms, update_json, created_at) VALUES (?, ?, ?, ?, ?)",
            (request_id, node, elapsed_ms, json.dumps(update, default=str), _now()),
        )
        self._conn.commit()

    def log_llm_call(
        self, request_id: str, node: str, system_prompt: str | None, prompt: str, response: str, elapsed_ms: float
    ) -> None:
        self._conn.execute(
            """
            INSERT INTO llm_calls (request_id, node, system_prompt, prompt, response, elapsed_ms, created_at)
            VALUES (?, ?, ?, ?, ?, ?, ?)
            """,
            (request_id, node, system_prompt, prompt, response, elapsed_ms, _now()),
        )
        self._conn.commit()

    def list_requests(self, limit: int = 50) -> list[dict]:
        rows = self._conn.execute(
            f"""
            SELECT {", ".join(self._REQUEST_LOG_COLUMNS)}
            FROM request_logs
            ORDER BY id DESC
            LIMIT ?
            """,
            (limit,),
        ).fetchall()
        return [self._row_to_request_dict(row) for row in rows]

    def get_request_with_events(self, request_id: str) -> dict | None:
        row = self._conn.execute(
            f"""
            SELECT {", ".join(self._REQUEST_LOG_COLUMNS)}
            FROM request_logs
            WHERE request_id = ?
            """,
            (request_id,),
        ).fetchone()
        if row is None:
            return None
        result = self._row_to_request_dict(row)

        events = self._conn.execute(
            "SELECT node, elapsed_ms, update_json, created_at FROM node_events WHERE request_id = ? ORDER BY id ASC",
            (request_id,),
        ).fetchall()
        result["events"] = [
            {"node": node, "elapsed_ms": elapsed_ms, "update": json.loads(update_json), "created_at": created_at}
            for node, elapsed_ms, update_json, created_at in events
        ]

        llm_calls = self._conn.execute(
            """
            SELECT node, system_prompt, prompt, response, elapsed_ms, created_at
            FROM llm_calls WHERE request_id = ? ORDER BY id ASC
            """,
            (request_id,),
        ).fetchall()
        result["llm_calls"] = [
            {
                "node": node,
                "system_prompt": system_prompt,
                "prompt": prompt,
                "response": response,
                "elapsed_ms": elapsed_ms,
                "created_at": created_at,
            }
            for node, system_prompt, prompt, response, elapsed_ms, created_at in llm_calls
        ]
        return result

    def log_ingestion_warning(self, doc_id: str, warning_type: str, details: str = "") -> None:
        self._conn.execute(
            "INSERT INTO ingestion_warnings (doc_id, warning_type, details, created_at) VALUES (?, ?, ?, ?)",
            (doc_id, warning_type, details, _now()),
        )
        self._conn.commit()

    def get_ingestion_warnings(self, doc_id: str) -> list[dict]:
        rows = self._conn.execute(
            "SELECT warning_type, details, created_at FROM ingestion_warnings WHERE doc_id = ? ORDER BY id ASC",
            (doc_id,),
        ).fetchall()
        return [
            {"warning_type": row[0], "details": row[1], "created_at": row[2]}
            for row in rows
        ]
