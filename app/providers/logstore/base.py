from abc import ABC, abstractmethod
from dataclasses import dataclass

from app.graph.state import Message


@dataclass
class RequestLog:
    """One row of performance data for a single /chat request."""

    request_id: str
    session_id: str
    query: str
    rewritten_query: str | None
    used_rag: bool
    retry_count: int
    chunks_retrieved: int
    retrieval_ms: float
    generation_ms: float
    total_ms: float
    prompt_tokens: int
    completion_tokens: int
    hit_fallback: bool


class LogStore(ABC):
    """Contract for persisting conversation history and request performance
    data. SQLite now, swappable to Postgres later via config.py - same
    pattern as every other provider in this app."""

    @abstractmethod
    def add_message(self, session_id: str, role: str, content: str, citations: list[dict] | None = None) -> None:
        raise NotImplementedError

    @abstractmethod
    def get_history(self, session_id: str, limit: int = 10) -> list[Message]:
        """Return the most recent `limit` messages for a session, oldest first."""
        raise NotImplementedError

    @abstractmethod
    def log_request(self, log: RequestLog) -> None:
        raise NotImplementedError

    @abstractmethod
    def list_sessions(self) -> list[dict]:
        """Return a list of dicts with keys: session_id, title, last_message_at,
        message_count, ordered by recency. `title` is derived from the first
        message in the conversation (truncated), not stored separately - a
        conversation's title is always implicit in its own first message."""
        raise NotImplementedError

    @abstractmethod
    def delete_session(self, session_id: str) -> None:
        """Delete all messages and request logs for a session."""
        raise NotImplementedError

    @abstractmethod
    def log_node_event(self, request_id: str, node: str, elapsed_ms: float, update: dict) -> None:
        """Record one graph node's execution within a single /chat request -
        the per-node trace `RequestsView` (frontend) drills into. `update`
        is the JSON-safe dict of what that node returned (see
        _to_jsonable in app/graph/build_graph.py)."""
        raise NotImplementedError

    @abstractmethod
    def log_llm_call(
        self, request_id: str, node: str, system_prompt: str | None, prompt: str, response: str, elapsed_ms: float
    ) -> None:
        """Record one LLM call (prompt in, response out) made while a graph
        node was executing - see LoggingLLMProvider, which is the only
        caller of this method."""
        raise NotImplementedError

    @abstractmethod
    def list_requests(self, limit: int = 50) -> list[dict]:
        """Return the most recent `limit` request_logs rows, newest first."""
        raise NotImplementedError

    @abstractmethod
    def get_request_with_events(self, request_id: str) -> dict | None:
        """Return one request_logs row merged with its ordered node_events
        (key "events") and ordered llm_calls (key "llm_calls"), or None if
        request_id doesn't exist."""
        raise NotImplementedError

    @abstractmethod
    def log_ingestion_warning(self, doc_id: str, warning_type: str, details: str = "") -> None:
        """Record a non-fatal warning during document ingestion (e.g., table/figure parsing fallback)."""
        raise NotImplementedError

    @abstractmethod
    def get_ingestion_warnings(self, doc_id: str) -> list[dict]:
        """Return the warnings recorded for a specific document."""
        raise NotImplementedError
