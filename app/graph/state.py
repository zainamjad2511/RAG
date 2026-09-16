from typing import TypedDict, NotRequired

from app.providers.vectorstore.base import RetrievedChunk


class Message(TypedDict):
    role: str
    content: str
    citations: NotRequired[list[dict] | None]


class GraphState(TypedDict):
    session_id: str
    request_id: str
    query: str
    rewritten_query: str | None
    history: list[Message]
    needs_rag: bool | None
    retrieved_docs: list[RetrievedChunk]
    docs_sufficient: bool | None
    retry_count: int
    final_response: str | None
    citations: list[dict]
    reasoning_output: str | None
