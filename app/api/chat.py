import logging
import time
import uuid

from fastapi import APIRouter
from pydantic import BaseModel

from app.config import get_log_store
from app.graph.build_graph import get_compiled_graph
from app.graph.nodes.control import FALLBACK_MESSAGE
from app.graph.state import GraphState
from app.providers.logstore.base import RequestLog

logger = logging.getLogger("agentic_rag.chat")
router = APIRouter()


def approx_tokens(text: str) -> int:
    """Word-count-based token estimate - no tokenizer dependency, and every
    LLM provider here (Qwen/Ollama, OpenAI-compatible) would need a different
    real tokenizer anyway. Good enough for logging/observability, not billing."""
    return len(text.split())


class ChatRequest(BaseModel):
    query: str
    session_id: str | None = None


class Source(BaseModel):
    ticker: str
    form: str
    chunk_index: int
    score: float


class ChatResponse(BaseModel):
    answer: str
    sources: list[Source]
    session_id: str


@router.post("/chat", response_model=ChatResponse)
async def chat(request: ChatRequest) -> ChatResponse:
    session_id = request.session_id or str(uuid.uuid4())
    log_store = get_log_store()
    graph = get_compiled_graph()

    history = log_store.get_history(session_id)

    state: GraphState = {
        "session_id": session_id,
        "query": request.query,
        "rewritten_query": None,
        "history": history,
        "needs_rag": None,
        "retrieved_docs": [],
        "docs_sufficient": None,
        "retry_count": 0,
        "final_response": None,
    }

    t_start = time.perf_counter()
    result = await graph.ainvoke(state)
    total_ms = (time.perf_counter() - t_start) * 1000

    answer = result["final_response"]
    log_store.add_message(session_id, "user", request.query)
    log_store.add_message(session_id, "assistant", answer)

    log_store.log_request(
        RequestLog(
            session_id=session_id,
            query=request.query,
            rewritten_query=result["rewritten_query"],
            used_rag=bool(result["needs_rag"]),
            retry_count=result["retry_count"],
            chunks_retrieved=len(result["retrieved_docs"]),
            # Per-node timing (retrieval vs generation split across 4 LLM
            # calls now) isn't instrumented yet - total_ms is accurate,
            # the split is deferred to the later observability/logs pass.
            retrieval_ms=0.0,
            generation_ms=total_ms,
            total_ms=total_ms,
            prompt_tokens=approx_tokens(request.query),
            completion_tokens=approx_tokens(answer),
            hit_fallback=answer == FALLBACK_MESSAGE,
        )
    )

    logger.info(
        "chat request: session=%s total=%.0fms used_rag=%s retry_count=%d chunks=%d hit_fallback=%s",
        session_id,
        total_ms,
        result["needs_rag"],
        result["retry_count"],
        len(result["retrieved_docs"]),
        answer == FALLBACK_MESSAGE,
        extra={
            "event": "chat_request",
            "session_id": session_id,
            "query": request.query,
            "total_ms": round(total_ms, 1),
            "used_rag": bool(result["needs_rag"]),
            "retry_count": result["retry_count"],
            "chunks_retrieved": len(result["retrieved_docs"]),
            "hit_fallback": answer == FALLBACK_MESSAGE,
        },
    )

    sources = [
        Source(
            ticker=chunk.metadata["ticker"],
            form=chunk.metadata["form"],
            chunk_index=chunk.metadata["chunk_index"],
            score=chunk.score,
        )
        for chunk in result["retrieved_docs"]
    ]
    return ChatResponse(answer=answer, sources=sources, session_id=session_id)
