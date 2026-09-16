import json
import logging
import time
import uuid

from fastapi import APIRouter, Request, HTTPException
from fastapi.responses import StreamingResponse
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


STATUS_LABELS = {
    "query_rewriter": "Reading your question...",
    "orchestrator": "Deciding if a search is needed...",
    "retrieve": "Searching documents...",
    "rerank": "Ranking results...",
    "evaluator": "Checking if that's enough...",
    "increment_retry": "Not enough - trying a different search...",
    "table_reasoning": "Running data analysis...",
    "generator": "Writing the answer...",
    "fallback": "Not enough information to answer confidently...",
}


MAX_QUERY_LENGTH = 4000

@router.post("/chat")
async def chat(request: ChatRequest, fastapi_request: Request):
    if len(request.query) > MAX_QUERY_LENGTH:
        raise HTTPException(status_code=400, detail=f"Query too long. Maximum length is {MAX_QUERY_LENGTH} characters.")

    session_id = request.session_id or str(uuid.uuid4())
    request_id = str(uuid.uuid4())
    log_store = get_log_store()
    graph = get_compiled_graph()

    history = log_store.get_history(session_id)

    state: GraphState = {
        "session_id": session_id,
        "request_id": request_id,
        "query": request.query,
        "rewritten_query": None,
        "history": history,
        "needs_rag": None,
        "retrieved_docs": [],
        "docs_sufficient": None,
        "retry_count": 0,
        "final_response": None,
        "citations": [],
    }

    async def generate():
        t_start = time.perf_counter()
        final_state = state.copy()
        
        try:
            async for event_type, payload in graph.astream(state, stream_mode=["custom", "updates"]):
                if await fastapi_request.is_disconnected():
                    logger.info("Client disconnected, stopping stream")
                    break

                if event_type == "custom":
                    if isinstance(payload, dict) and payload.get("type") == "start":
                        # generator_node's own "I'm about to begin" signal -
                        # emitted here, before any delta, so the status line
                        # shows *before* the answer starts appearing rather
                        # than after (the "updates" event below only fires
                        # once the node has already finished, which for a
                        # streaming node is too late).
                        yield f"event: status\ndata: {json.dumps({'stage': 'generator', 'label': STATUS_LABELS['generator']})}\n\n"
                    else:
                        # A plain-string token delta from generator_node.
                        yield f"event: delta\ndata: {json.dumps({'text': payload})}\n\n"
                elif event_type == "updates":
                    # This is a node finishing
                    for node_name, node_state in payload.items():
                        final_state.update(node_state)
                        if node_name == "generator":
                            # Status for this node was already sent via the
                            # start signal above - don't send a second,
                            # now-redundant one just as the answer finishes.
                            continue
                        if label := STATUS_LABELS.get(node_name):
                            yield f"event: status\ndata: {json.dumps({'stage': node_name, 'label': label})}\n\n"
                            
            # Final logging after stream completes successfully (and wasn't disconnected)
            if not await fastapi_request.is_disconnected():
                total_ms = (time.perf_counter() - t_start) * 1000
                answer = final_state.get("final_response", "")
                
                citations = [
                    {
                        "source_filename": c.get("source_filename"),
                        "doc_title": c.get("doc_title"),
                        "page_no": c.get("page_no"),
                        "doc_id": c.get("doc_id"),
                        "bboxes": c.get("bboxes"),
                    }
                    for c in final_state.get("citations", [])
                ]
                
                log_store.add_message(session_id, "user", request.query)
                log_store.add_message(session_id, "assistant", answer, citations=citations)

                log_store.log_request(
                    RequestLog(
                        request_id=request_id,
                        session_id=session_id,
                        query=request.query,
                        rewritten_query=final_state.get("rewritten_query"),
                        used_rag=bool(final_state.get("needs_rag")),
                        retry_count=final_state.get("retry_count", 0),
                        chunks_retrieved=len(final_state.get("retrieved_docs", [])),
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
                    final_state.get("needs_rag"),
                    final_state.get("retry_count", 0),
                    len(final_state.get("retrieved_docs", [])),
                    answer == FALLBACK_MESSAGE,
                )

                done_payload = {
                    "answer": answer,
                    "citations": citations,
                    "session_id": session_id,
                    "needs_rag": bool(final_state.get("needs_rag"))
                }
                yield f"event: done\ndata: {json.dumps(done_payload)}\n\n"

        except Exception as e:
            logger.exception("Error during graph stream")
            yield f"event: error\ndata: {json.dumps({'message': str(e)})}\n\n"

    return StreamingResponse(generate(), media_type="text/event-stream")
