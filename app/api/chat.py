import logging
import time

from fastapi import APIRouter
from pydantic import BaseModel

from app.config import get_embedding_provider, get_llm_provider, get_vector_store

logger = logging.getLogger("agentic_rag.chat")
router = APIRouter()


def approx_tokens(text: str) -> int:
    """Word-count-based token estimate - no tokenizer dependency, and every
    LLM provider here (Qwen/Ollama, OpenAI-compatible) would need a different
    real tokenizer anyway. Good enough for logging/observability, not billing."""
    return len(text.split())


class ChatRequest(BaseModel):
    query: str
    top_k: int = 5


class Source(BaseModel):
    ticker: str
    form: str
    chunk_index: int
    score: float


class ChatResponse(BaseModel):
    answer: str
    sources: list[Source]


def build_prompt(query: str, context_chunks: list[str]) -> str:
    context = "\n\n".join(context_chunks)
    return (
        f"Context from SEC filings:\n{context}\n\n"
        f"Question: {query}\n\n"
        "Answer using only the context above. If the context doesn't contain "
        "the answer, say so instead of guessing."
    )


@router.post("/chat", response_model=ChatResponse)
async def chat(request: ChatRequest) -> ChatResponse:
    embedder = get_embedding_provider()
    store = get_vector_store()
    llm = get_llm_provider()

    t_start = time.perf_counter()

    query_vector = embedder.embed([request.query])[0]
    retrieved = store.query(query_vector, top_k=request.top_k)
    t_retrieved = time.perf_counter()

    prompt = build_prompt(request.query, [chunk.text for chunk in retrieved])
    answer = await llm.complete(prompt)
    t_done = time.perf_counter()

    retrieval_ms = (t_retrieved - t_start) * 1000
    generation_ms = (t_done - t_retrieved) * 1000
    prompt_tokens = approx_tokens(prompt)
    completion_tokens = approx_tokens(answer)

    logger.info(
        "chat request: retrieval=%.0fms generation=%.0fms total=%.0fms "
        "chunks=%d prompt_tokens~=%d completion_tokens~=%d",
        retrieval_ms,
        generation_ms,
        retrieval_ms + generation_ms,
        len(retrieved),
        prompt_tokens,
        completion_tokens,
    )

    sources = [
        Source(
            ticker=chunk.metadata["ticker"],
            form=chunk.metadata["form"],
            chunk_index=chunk.metadata["chunk_index"],
            score=chunk.score,
        )
        for chunk in retrieved
    ]
    return ChatResponse(answer=answer, sources=sources)
