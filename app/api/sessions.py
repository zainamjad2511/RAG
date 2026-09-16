from fastapi import APIRouter
from pydantic import BaseModel

from app.config import get_log_store

router = APIRouter()

class SessionSummary(BaseModel):
    session_id: str
    title: str
    last_message_at: str
    message_count: int

class MessageOut(BaseModel):
    role: str
    content: str
    citations: list[dict] | None = None

@router.get("/sessions", response_model=list[SessionSummary])
async def get_sessions():
    log_store = get_log_store()
    return log_store.list_sessions()

@router.get("/sessions/{session_id}", response_model=list[MessageOut])
async def get_session(session_id: str):
    log_store = get_log_store()
    # A much higher cap than the 10-message recency window /chat uses
    # internally for the query rewriter - this is "show me the whole
    # conversation in the UI", a different job with a different limit.
    history = log_store.get_history(session_id, limit=200)
    return [{"role": m["role"], "content": m["content"], "citations": m.get("citations")} for m in history]

@router.delete("/sessions/{session_id}")
async def delete_session(session_id: str):
    log_store = get_log_store()
    log_store.delete_session(session_id)
    return {"status": "ok"}
