from enum import Enum
from functools import lru_cache

from pydantic_settings import BaseSettings, SettingsConfigDict

from app.providers.documentparser.base import DocumentParser, ParsedDocument, UnsupportedFormatError
from app.providers.embeddings.base import EmbeddingProvider
from app.providers.figurestore.base import FigureStore
from app.providers.keyword.base import KeywordStore
from app.providers.llm.base import LLMProvider
from app.providers.logstore.base import LogStore
from app.providers.reranker.base import Reranker
from app.providers.tablestore.base import TableStore
from app.providers.vectorstore.base import VectorStore
from app.providers.vision.base import VisionProvider


class LLMProviderName(str, Enum):
    QWEN = "qwen"
    OPENAI = "openai"


class RawDocumentStoreProviderName(str, Enum):
    LOCAL = "local"


class Settings(BaseSettings):
    model_config = SettingsConfigDict(env_file=".env", env_file_encoding="utf-8")

    # --- LLM ---
    llm_provider: LLMProviderName = LLMProviderName.QWEN
    qwen_base_url: str = "http://localhost:11434"
    qwen_model: str = "qwen2.5:7b"
    openai_api_key: str | None = None
    openai_model: str = "gpt-4o-mini"
    # Leave unset to hit real OpenAI. Set to point OpenAIProvider at any other
    # server that speaks the same /v1/chat/completions contract (e.g. an
    # SGLang/vLLM server exposing an OpenAI-compatible API).
    openai_base_url: str | None = None

    # --- Embeddings ---
    embedding_model: str = "BAAI/bge-small-en-v1.5"

    # --- Vector store ---
    chroma_persist_path: str = "./data/chroma"
    # The collection name is the storage key: changing it makes an existing
    # corpus unreachable (queries silently return nothing) until everything
    # is re-ingested, so treat it as fixed once documents are loaded.
    chroma_collection: str = "documents"

    # --- Reranker ---
    reranker_model: str = "BAAI/bge-reranker-base"

    # --- Chunking (used starting V1) ---
    chunk_size: int = 500
    chunk_overlap: int = 50

    # --- Log store (used starting V2) ---
    log_db_path: str = "./data/agentic_rag.db"

    # --- Keyword store / hybrid retrieval (used starting V2) ---
    bm25_persist_path: str = "./data/bm25_index.pkl"

    # --- Agentic loop (used starting V2) ---
    max_retries: int = 2

    # One or two sentences describing what the ingested corpus is about, shown
    # to the orchestrator so it can tell a question the documents cover from
    # genuine small talk. Document *titles* are listed automatically from the
    # vector store (see app/graph/corpus.py); this is for the topic context
    # titles don't convey - e.g. "HR policy: leave, benefits, conduct".
    # Optional: leave unset and the orchestrator sees the title list alone.
    corpus_description: str | None = None

    # --- Vision / figure captioning (used starting V4) ---
    # The main LLM (SGLang server) has no vision projector loaded - Gemini's
    # free tier is used for image captioning only, at ingestion time.
    gemini_api_key: str | None = None
    gemini_model: str = "gemini-3.5-flash-lite"

    # --- Document parsing (used starting the multi-modal ingestion rebuild) ---
    max_document_size_mb: int = 200

    # --- Raw Document Storage (used for citation navigation) ---
    raw_document_store_provider: RawDocumentStoreProviderName = RawDocumentStoreProviderName.LOCAL
    raw_document_store_path: str = "./data/documents"


settings = Settings()


# lru_cache(maxsize=1) makes each factory build its provider once and reuse
# it for the process lifetime - without this, every /chat request would
# reconstruct the embedding/reranker model from scratch (real per-call cost,
# not just a one-time load).
@lru_cache(maxsize=1)
def get_llm_provider() -> LLMProvider:
    """Build the active LLM provider from settings. This is the only place
    in the app that decides Qwen vs OpenAI - everything else depends on
    LLMProvider and never sees this branch."""
    from app.providers.llm.logging_provider import LoggingLLMProvider

    if settings.llm_provider == LLMProviderName.OPENAI:
        from app.providers.llm.openai_provider import OpenAIProvider

        if not settings.openai_api_key:
            raise ValueError("OPENAI_API_KEY must be set to use the openai LLM provider")
        return LoggingLLMProvider(
            OpenAIProvider(
                api_key=settings.openai_api_key,
                model=settings.openai_model,
                base_url=settings.openai_base_url,
            )
        )

    from app.providers.llm.qwen_ollama import QwenOllamaProvider

    return LoggingLLMProvider(QwenOllamaProvider(base_url=settings.qwen_base_url, model=settings.qwen_model))


@lru_cache(maxsize=1)
def get_embedding_provider() -> EmbeddingProvider:
    from app.providers.embeddings.bge_local import BGELocalEmbedder

    return BGELocalEmbedder(model_name=settings.embedding_model)


@lru_cache(maxsize=1)
def get_vector_store() -> VectorStore:
    from app.providers.vectorstore.chroma_store import ChromaStore

    return ChromaStore(persist_path=settings.chroma_persist_path, collection_name=settings.chroma_collection)


@lru_cache(maxsize=1)
def get_reranker() -> Reranker:
    from app.providers.reranker.bge_reranker import BGEReranker

    return BGEReranker(model_name=settings.reranker_model)


@lru_cache(maxsize=1)
def get_log_store() -> LogStore:
    from app.providers.logstore.sqlite_store import SQLiteLogStore

    return SQLiteLogStore(db_path=settings.log_db_path)


@lru_cache(maxsize=1)
def get_keyword_store() -> KeywordStore:
    from app.providers.keyword.bm25_store import BM25KeywordStore

    return BM25KeywordStore(persist_path=settings.bm25_persist_path)


@lru_cache(maxsize=1)
def get_table_store() -> TableStore:
    from app.providers.tablestore.sqlite_store import SQLiteTableStore

    # Same db file as LogStore (different table) - simplest option while the
    # data volume is this small; would split out if that ever becomes a
    # contention/scale concern.
    return SQLiteTableStore(db_path=settings.log_db_path)


@lru_cache(maxsize=1)
def get_figure_store() -> FigureStore:
    from app.providers.figurestore.sqlite_store import SQLiteFigureStore

    # Same db file as LogStore/TableStore (different table) - same rationale
    # as get_table_store().
    return SQLiteFigureStore(db_path=settings.log_db_path)


@lru_cache(maxsize=1)
def get_document_parser(format: str = "pdf") -> DocumentParser:
    """Seam 1 factory. Only "pdf" exists today (DoclingPdfParser) - other
    formats are separate implementations of the same DocumentParser
    contract, added when an actual source needs them (see
    docs/multimodal-ingestion-architecture.md, Seam 1)."""
    if format != "pdf":
        raise UnsupportedFormatError(f"No DocumentParser implementation for format: {format!r}")

    from app.providers.documentparser.docling_parser import DoclingPdfParser

    return DoclingPdfParser(max_size_mb=settings.max_document_size_mb)


@lru_cache(maxsize=1)
def get_vision_provider() -> VisionProvider:
    from app.providers.vision.gemini_provider import GeminiProvider

    if not settings.gemini_api_key:
        raise ValueError("GEMINI_API_KEY must be set to use figure captioning")
    return GeminiProvider(api_key=settings.gemini_api_key, model=settings.gemini_model)


def get_chunker(parsed_document: ParsedDocument):
    """Seam 5 factory. Dynamically selects the chunking strategy based on whether
    the document has reliable heading structure."""
    from app.ingestion.chunker import FallbackChunker, HeadingAwareChunker
    from app.ingestion.chunker_base import Chunker
    
    if any(block.is_heading for block in parsed_document.text_blocks):
        return HeadingAwareChunker()
    return FallbackChunker()


@lru_cache(maxsize=1)
def get_raw_document_store() -> "RawDocumentStore":
    from app.providers.rawdocstore.base import RawDocumentStore
    from app.providers.rawdocstore.local_store import LocalRawDocumentStore

    if settings.raw_document_store_provider == RawDocumentStoreProviderName.LOCAL:
        return LocalRawDocumentStore(base_dir=settings.raw_document_store_path)
    
    raise ValueError(f"Unknown raw_document_store_provider: {settings.raw_document_store_provider}")
