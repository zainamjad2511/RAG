from fastapi import FastAPI
from fastapi.middleware.cors import CORSMiddleware

from app.api.chat import router as chat_router
from app.api.documents import router as documents_router
from app.api.requests import router as requests_router
from app.api.sessions import router as sessions_router
from app.logging_config import setup_logging

setup_logging()

app = FastAPI(title="Agentic RAG")

# Local dev only - the Next.js frontend (port 3000) is a different origin
# than this API (port 8000), so the browser blocks the request without this.
app.add_middleware(
    CORSMiddleware,
    allow_origins=["http://localhost:3001"],
    allow_methods=["*"],
    allow_headers=["*"],
)

app.include_router(chat_router)
app.include_router(documents_router)
app.include_router(sessions_router)
app.include_router(requests_router)


@app.get("/health")
def health() -> dict[str, str]:
    return {"status": "ok"}
