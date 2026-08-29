import asyncio
import logging
import uuid
from pathlib import Path

from fastapi import APIRouter, BackgroundTasks, HTTPException, UploadFile
from pydantic import BaseModel

from app.config import get_figure_store, get_keyword_store, get_table_store, get_vector_store
from app.graph.corpus import reset_cache
from app.ingestion.pipeline import ingest_document
from app.ingestion.status import get_status_ledger

router = APIRouter()

MAX_FILE_SIZE = 50 * 1024 * 1024  # 50MB
RAW_DOCS_DIR = Path("data/raw_docs")


class DocumentResponse(BaseModel):
    doc_id: str
    filename: str
    status: str
    error: str | None = None


def run_ingestion_task(doc_id: str, path: str, filename: str):
    ledger = get_status_ledger()
    try:
        # In FastAPI, BackgroundTasks run in a separate thread. Since ingest_document is async,
        # we need to run it in a new event loop.
        asyncio.run(ingest_document(doc_id, path, filename))
        
        ledger.set_status(doc_id, filename, "ready")
        reset_cache()
    except Exception as e:
        logger = logging.getLogger("agentic_rag.ingestion")
        logger.exception("Ingestion failed")

        # Roll back rather than leave partial rows behind. ingest_document()
        # can fail after some table/figure records were already saved but
        # before the chunks that would reference them were ever embedded and
        # upserted - without this, those rows become permanently orphaned:
        # doc_id is a fresh uuid4 on every upload, so a retry never revisits
        # (and never cleans up) the failed one.
        for store in (get_vector_store(), get_keyword_store(), get_table_store(), get_figure_store()):
            try:
                store.delete_by_doc(doc_id)
            except Exception:
                logger.exception("Rollback delete_by_doc failed for store=%s doc_id=%s", type(store).__name__, doc_id)

        ledger.set_status(doc_id, filename, "failed", str(e))


@router.post("/documents", response_model=DocumentResponse)
async def upload_document(file: UploadFile, background_tasks: BackgroundTasks):
    if not file.filename.lower().endswith(".pdf"):
        raise HTTPException(status_code=400, detail="Only PDF files are supported.")

    doc_id = str(uuid.uuid4())
    filename = file.filename
    RAW_DOCS_DIR.mkdir(parents=True, exist_ok=True)
    file_path = RAW_DOCS_DIR / f"{doc_id}_{filename}"

    size = 0
    with open(file_path, "wb") as f:
        while chunk := await file.read(1024 * 1024):
            size += len(chunk)
            if size > MAX_FILE_SIZE:
                file_path.unlink(missing_ok=True)
                raise HTTPException(status_code=413, detail="File too large. Maximum size is 50MB.")
            f.write(chunk)

    ledger = get_status_ledger()
    ledger.set_status(doc_id, filename, "processing")
    
    background_tasks.add_task(run_ingestion_task, doc_id, str(file_path), filename)
    return DocumentResponse(doc_id=doc_id, filename=filename, status="processing")


@router.get("/documents", response_model=list[DocumentResponse])
async def list_documents():
    ledger = get_status_ledger()
    vector_store = get_vector_store()
    
    docs = []
    
    ledger_docs = ledger.get_all()
    for d in ledger_docs:
        if d.status in ("processing", "failed"):
            docs.append(DocumentResponse(doc_id=d.doc_id, filename=d.filename, status=d.status, error=d.error))
            
    ready_docs = vector_store.list_documents()
    for d in ready_docs:
        title = d.get("source_filename") or d.get("doc_title") or d["doc_id"]
        docs.append(DocumentResponse(doc_id=d["doc_id"], filename=title, status="ready"))
        
    return docs
