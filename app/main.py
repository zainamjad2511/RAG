import logging
from contextlib import asynccontextmanager

from fastapi import FastAPI
from fastapi.middleware.cors import CORSMiddleware

from app.api.chat import router as chat_router
from app.api.documents import router as documents_router
from app.api.requests import router as requests_router
from app.api.sessions import router as sessions_router
from app.config import get_document_parser, get_embedding_provider, get_reranker
from app.logging_config import setup_logging

setup_logging()

logger = logging.getLogger("agentic_rag.startup")


@asynccontextmanager
async def lifespan(app: FastAPI):
    # These are all @lru_cache(maxsize=1) factories that import heavy,
    # import-order-sensitive libraries (numpy/scipy/docling, torch/
    # sentence-transformers) on first call. Left lazy, that first call can
    # happen from two different request-handling threads at once (document
    # upload runs in a threadpool via run_in_threadpool) - CPython's import
    # lock then lets one thread observe another's partially-initialized
    # module, which surfaces as a `numpy._typing` ImportError or a
    # `numpy.dtypes` RecursionError with no connection to the actual
    # request. Forcing the imports here, single-threaded, before the app
    # accepts any traffic, removes the race - and moves the one-time model
    # load latency to startup instead of a random first request.
    logger.info("warming up document parser, embedder, reranker...")
    get_document_parser("pdf")
    get_embedding_provider()
    get_reranker()
    logger.info("warm-up complete")
    yield


app = FastAPI(title="Agentic RAG", lifespan=lifespan)

# Local dev only - the Next.js frontend (port 3000) is a different origin
# than this API (port 8000), so the browser blocks the request without this.
app.add_middleware(
    CORSMiddleware,
    allow_origins=["http://localhost:3000", "http://localhost:3001"],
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
