from abc import ABC, abstractmethod
from dataclasses import dataclass

from app.graph.state import Message


@dataclass
class RequestLog:
    """One row of performance data for a single /chat request."""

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
    def add_message(self, session_id: str, role: str, content: str) -> None:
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
