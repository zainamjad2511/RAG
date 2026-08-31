import asyncio
import logging
import re
import uuid
from pathlib import Path

from fastapi import APIRouter, BackgroundTasks, HTTPException, UploadFile
from pydantic import BaseModel

from app.config import get_figure_store, get_keyword_store, get_table_store, get_vector_store, settings
from app.graph.corpus import reset_cache
from app.ingestion.pipeline import ingest_document
from app.ingestion.status import get_status_ledger

router = APIRouter()

RAW_DOCS_DIR = Path("data/raw_docs")

_SLUG_MAX_CHARS = 40


def _slugify(text: str) -> str:
    """A short, readable stand-in for a raw uuid4 in logs/paths - not meant
    to be unique on its own, which is why upload_document() always appends
    a uuid4 suffix to it."""
    slug = re.sub(r"[^a-z0-9]+", "-", text.lower()).strip("-")
    return slug[:_SLUG_MAX_CHARS].strip("-") or "document"


def _title_from_filename(stem: str) -> str:
    """"employee_handbook-2024" -> "Employee Handbook 2024" - there's no
    metadata step in an upload flow, so the filename is all there is."""
    words = re.sub(r"[_-]+", " ", stem).split()
    return " ".join(w.capitalize() for w in words) or stem


class DocumentResponse(BaseModel):
    doc_id: str
    filename: str
    status: str
    error: str | None = None


def run_ingestion_task(doc_id: str, path: str, filename: str, title: str):
    logger = logging.getLogger("agentic_rag.ingestion")
    ledger = get_status_ledger()
    try:
        # In FastAPI, BackgroundTasks run in a separate thread. Since ingest_document is async,
        # we need to run it in a new event loop.
        asyncio.run(ingest_document(doc_id, path, title))

        ledger.set_status(doc_id, filename, "ready")
        reset_cache()
    except Exception as e:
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
    finally:
        # The raw upload is only ever read once, during parser.parse() inside
        # ingest_document() above - nothing downstream (citations, re-serving
        # the original file) reads it again. Left on disk otherwise, since
        # doc_id is a fresh uuid4 on every upload (even re-uploading the same
        # file), every attempt - successful, failed, or a retry after a typo -
        # permanently accumulates its own full copy under data/raw_docs/.
        try:
            file_path = Path(path)
            doc_dir = file_path.parent
            file_path.unlink(missing_ok=True)
            # Only rmdir the per-doc_id directory upload_document() created
            # (RAW_DOCS_DIR/doc_id/filename) - never a caller-supplied path
            # outside it, so a test or future caller passing an arbitrary
            # path can't make this touch an unrelated shared directory.
            if doc_dir.parent.resolve() == RAW_DOCS_DIR.resolve() and doc_dir.name == doc_id:
                doc_dir.rmdir()
        except OSError:
            logger.exception("Failed to clean up raw upload for doc_id=%s path=%s", doc_id, path)


@router.post("/documents", response_model=DocumentResponse)
async def upload_document(file: UploadFile, background_tasks: BackgroundTasks):
    if not file.filename.lower().endswith(".pdf"):
        raise HTTPException(status_code=400, detail="Only PDF files are supported.")

    chunk = await file.read(5)
    if not chunk.startswith(b"%PDF-"):
        raise HTTPException(status_code=400, detail="File is not a valid PDF document.")
    await file.seek(0)

    filename = Path(file.filename).name
    stem = Path(filename).stem
    # Slug for readability in logs/paths, uuid4 suffix for actual uniqueness -
    # two documents both named "handbook.pdf" must still get distinct ids.
    doc_id = f"{_slugify(stem)}-{uuid.uuid4().hex[:8]}"
    title = _title_from_filename(stem)

    # One directory per doc_id (itself already unique) holding the file under
    # its real name - so ingest_document's source_filename (derived from the
    # path's basename) is the name a user would actually recognize in a
    # citation, not a doc_id-prefixed internal storage name.
    doc_dir = RAW_DOCS_DIR / doc_id
    doc_dir.mkdir(parents=True, exist_ok=True)
    file_path = doc_dir / filename

    max_size_bytes = settings.max_document_size_mb * 1024 * 1024
    size = 0
    with open(file_path, "wb") as f:
        while chunk := await file.read(1024 * 1024):
            size += len(chunk)
            if size > max_size_bytes:
                file_path.unlink(missing_ok=True)
                raise HTTPException(
                    status_code=413,
                    detail=f"File too large. Maximum size is {settings.max_document_size_mb}MB.",
                )
            f.write(chunk)

    ledger = get_status_ledger()
    ledger.set_status(doc_id, filename, "processing")

    background_tasks.add_task(run_ingestion_task, doc_id, str(file_path), filename, title)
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


@router.delete("/documents/{doc_id}")
async def delete_document(doc_id: str):
    logger = logging.getLogger("agentic_rag.ingestion")
    
    # 1. Remove from all stores
    from app.config import get_keyword_store, get_table_store, get_figure_store
    
    for store in (get_vector_store(), get_keyword_store(), get_table_store(), get_figure_store()):
        try:
            store.delete_by_doc(doc_id)
        except Exception:
            logger.exception("Failed to delete from store=%s doc_id=%s", type(store).__name__, doc_id)
            
    # 2. Remove from ledger
    ledger = get_status_ledger()
    ledger.remove(doc_id)
    
    # 3. Clean up raw doc directory if it exists
    doc_dir = RAW_DOCS_DIR / doc_id
    if doc_dir.exists() and doc_dir.is_dir():
        import shutil
        shutil.rmtree(doc_dir, ignore_errors=True)
        
    return {"status": "ok"}

