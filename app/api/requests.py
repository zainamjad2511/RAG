from fastapi import APIRouter, HTTPException
from pydantic import BaseModel

from app.config import get_log_store

router = APIRouter()


class RequestSummary(BaseModel):
    request_id: str | None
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
    created_at: str


class NodeEvent(BaseModel):
    node: str
    elapsed_ms: float
    update: dict
    created_at: str


class LlmCall(BaseModel):
    node: str
    system_prompt: str | None
    prompt: str
    response: str
    elapsed_ms: float
    created_at: str


class RequestDetail(RequestSummary):
    events: list[NodeEvent]
    llm_calls: list[LlmCall]


@router.get("/requests", response_model=list[RequestSummary])
async def get_requests(limit: int = 50):
    log_store = get_log_store()
    return log_store.list_requests(limit)


@router.get("/requests/{request_id}", response_model=RequestDetail)
async def get_request(request_id: str):
    log_store = get_log_store()
    result = log_store.get_request_with_events(request_id)
    if result is None:
        raise HTTPException(status_code=404, detail="Request not found")
    return result
