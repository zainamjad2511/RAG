from fastapi import APIRouter
from pydantic import BaseModel

from app.config import get_embedding_provider, get_llm_provider, get_vector_store

router = APIRouter()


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

    query_vector = embedder.embed([request.query])[0]
    retrieved = store.query(query_vector, top_k=request.top_k)

    prompt = build_prompt(request.query, [chunk.text for chunk in retrieved])
    answer = await llm.complete(prompt)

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
