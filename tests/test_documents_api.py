from pathlib import Path

import pytest
from fastapi import FastAPI
from fastapi.testclient import TestClient
from unittest.mock import MagicMock, patch

from app.api.documents import _slugify, _title_from_filename, router, run_ingestion_task
from app.ingestion.status import UploadStatus

app = FastAPI()
app.include_router(router)
client = TestClient(app)

@pytest.fixture
def mock_ledger():
    with patch("app.api.documents.get_status_ledger") as mock:
        ledger = MagicMock()
        ledger.get_all.return_value = []
        mock.return_value = ledger
        yield ledger

@pytest.fixture
def mock_vector_store():
    with patch("app.api.documents.get_vector_store") as mock:
        vector_store = MagicMock()
        vector_store.list_documents.return_value = []
        mock.return_value = vector_store
        yield vector_store

@pytest.fixture
def mock_all_stores():
    """All four stores run_ingestion_task's rollback path sweeps on failure."""
    with (
        patch("app.api.documents.get_vector_store") as vs,
        patch("app.api.documents.get_keyword_store") as ks,
        patch("app.api.documents.get_table_store") as ts,
        patch("app.api.documents.get_figure_store") as fs,
        patch("app.config.get_raw_document_store") as raw,
    ):
        from unittest.mock import AsyncMock
        raw.return_value.save = AsyncMock()
        raw.return_value.delete = AsyncMock()
        raw.return_value.exists = AsyncMock()
        stores = {"vector": vs.return_value, "keyword": ks.return_value, "table": ts.return_value, "figure": fs.return_value, "raw": raw.return_value}
        yield stores

# A minimal but structurally *real* single-page PDF - not just the "%PDF-"
# magic bytes. Needed because upload_document() opens the file with pdfium
# to count pages (the MAX_DOCUMENT_PAGES guard), which throws on content
# that only satisfies the magic-byte check but isn't an actual parseable
# PDF - confirmed live: pypdfium2 opens this fine and reports 1 page.
FAKE_PDF_BYTES = (
    b"%PDF-1.4\n"
    b"1 0 obj<</Type/Catalog/Pages 2 0 R>>endobj\n"
    b"2 0 obj<</Type/Pages/Kids[3 0 R]/Count 1>>endobj\n"
    b"3 0 obj<</Type/Page/Parent 2 0 R/MediaBox[0 0 3 3]>>endobj\n"
    b"trailer<</Size 4/Root 1 0 R>>\n"
)


def test_upload_non_pdf():
    response = client.post("/documents", files={"file": ("test.txt", b"Hello", "text/plain")})
    assert response.status_code == 400
    assert "Only PDF files" in response.json()["detail"]


def test_upload_rejects_content_that_isnt_actually_a_pdf():
    """Extension alone isn't trusted - the magic bytes (%PDF-) must match too,
    since a client can name any file *.pdf."""
    response = client.post("/documents", files={"file": ("test.pdf", b"Hello", "application/pdf")})
    assert response.status_code == 400
    assert "not a valid PDF" in response.json()["detail"]


def test_upload_success(mock_ledger):
    # run_ingestion_task mocked out - FAKE_PDF_BYTES is now a real,
    # pdfium-openable PDF (needed for the page-count check below), which
    # means the real, unmocked task would run a full Docling conversion
    # synchronously (TestClient runs BackgroundTasks synchronously) -
    # confirmed live this takes 2+ minutes on first model load. This test
    # only cares about the upload endpoint's own synchronous response.
    with patch("app.api.documents.run_ingestion_task"):
        response = client.post("/documents", files={"file": ("test.pdf", FAKE_PDF_BYTES, "application/pdf")})

    assert response.status_code == 200
    data = response.json()
    assert data["filename"] == "test.pdf"
    assert data["status"] == "processing"
    assert mock_ledger.set_status.call_args_list[0][0][1] == "test.pdf"
    assert mock_ledger.set_status.call_args_list[0][0][2] == "processing"

def test_list_documents(mock_ledger, mock_vector_store):
    mock_ledger.get_all.return_value = [
        UploadStatus("doc1", "test1.pdf", "processing"),
        UploadStatus("doc2", "test2.pdf", "failed", "Err"),
        UploadStatus("doc3", "test3.pdf", "ready"),
    ]
    
    mock_vector_store.list_documents.return_value = [
        {"doc_id": "doc3", "source_filename": "test3.pdf"},
        {"doc_id": "doc4", "doc_title": "test4.pdf"},
    ]
    
    response = client.get("/documents")
    assert response.status_code == 200
    data = response.json()
    
    assert len(data) == 4
    assert data[0] == {"doc_id": "doc1", "filename": "test1.pdf", "status": "processing", "error": None}
    assert data[1] == {"doc_id": "doc2", "filename": "test2.pdf", "status": "failed", "error": "Err"}
    assert data[2] == {"doc_id": "doc3", "filename": "test3.pdf", "status": "ready", "error": None}
    assert data[3] == {"doc_id": "doc4", "filename": "test4.pdf", "status": "ready", "error": None}


# --- rollback on failed ingestion -----------------------------------------
#
# Real bug found in review: on a failed ingestion, the ledger was marked
# "failed" but nothing cleaned up any table/figure rows already written by
# the partially-completed pipeline run. Since doc_id is a fresh uuid4 on
# every upload, a retry never revisits (and so never cleans up) the failed
# one - the orphaned rows would sit in SQLite forever.

def test_a_failed_ingestion_rolls_back_all_four_stores(mock_ledger, mock_all_stores):
    with patch("app.api.documents.ingest_document", side_effect=RuntimeError("corrupt PDF")):
        run_ingestion_task("doc-x", "/tmp/doc-x.pdf", "doc-x.pdf", "Doc X")

    for name, store in mock_all_stores.items():
        if name == "raw":
            continue
        store.delete_by_doc.assert_called_once_with("doc-x"), f"{name} store was not rolled back"


def test_a_failed_ingestion_still_marks_the_ledger_failed(mock_ledger, mock_all_stores):
    with patch("app.api.documents.ingest_document", side_effect=RuntimeError("corrupt PDF")):
        run_ingestion_task("doc-x", "/tmp/doc-x.pdf", "doc-x.pdf", "Doc X")

    mock_ledger.set_status.assert_called_with("doc-x", "doc-x.pdf", "failed", "corrupt PDF")


def test_a_successful_ingestion_does_not_touch_any_store_directly(mock_ledger, mock_all_stores):
    """delete_by_doc is only a failure-path rollback here - the pre-ingest
    idempotency sweep already lives inside ingest_document() itself, not
    duplicated at this layer."""
    with patch("app.api.documents.ingest_document", return_value=(5, 1, 2)):
        run_ingestion_task("doc-x", "/tmp/doc-x.pdf", "doc-x.pdf", "Doc X")

    for name, store in mock_all_stores.items():
        if name == "raw":
            continue
        store.delete_by_doc.assert_not_called()
    mock_ledger.set_status.assert_called_with("doc-x", "doc-x.pdf", "ready")


def test_a_successful_ingestion_persists_the_raw_document(mock_ledger, mock_all_stores):
    with patch("app.api.documents.ingest_document", return_value=(5, 1, 2)):
        run_ingestion_task("doc-x", "/tmp/doc-x.pdf", "doc-x.pdf", "Doc X")

    mock_all_stores["raw"].save.assert_called_once_with("doc-x", Path("/tmp/doc-x.pdf"))


# --- raw document store failure isolation -----------------------------------
#
# Real bug found in review: get_raw_document_store().save() originally ran
# inside the same try block as ingest_document(), after the ledger was
# already marked "ready" - a failure purely in persisting the citation-view
# PDF (disk full, permission error, ...) would trip the same except branch
# that handles a genuinely corrupt/failed ingestion, rolling back the four
# stores that had just succeeded and flipping the ledger back to "failed"
# over an unrelated, non-critical step.

def test_a_raw_document_save_failure_does_not_roll_back_the_other_stores(mock_ledger, mock_all_stores):
    mock_all_stores["raw"].save.side_effect = OSError("disk full")

    with patch("app.api.documents.ingest_document", return_value=(5, 1, 2)):
        run_ingestion_task("doc-x", "/tmp/doc-x.pdf", "doc-x.pdf", "Doc X")

    for name, store in mock_all_stores.items():
        if name == "raw":
            continue
        store.delete_by_doc.assert_not_called()


def test_a_raw_document_save_failure_still_marks_the_ledger_ready(mock_ledger, mock_all_stores):
    mock_all_stores["raw"].save.side_effect = OSError("disk full")

    with patch("app.api.documents.ingest_document", return_value=(5, 1, 2)):
        run_ingestion_task("doc-x", "/tmp/doc-x.pdf", "doc-x.pdf", "Doc X")

    mock_ledger.set_status.assert_called_with("doc-x", "doc-x.pdf", "ready")


def test_one_store_failing_to_roll_back_does_not_block_the_others_or_the_ledger(mock_ledger, mock_all_stores):
    """Best-effort cleanup: a broken store during rollback must not prevent
    the other three from being cleaned, and must not leave the upload stuck
    in "processing" forever."""
    mock_all_stores["table"].delete_by_doc.side_effect = RuntimeError("db locked")

    with patch("app.api.documents.ingest_document", side_effect=RuntimeError("corrupt PDF")):
        run_ingestion_task("doc-x", "/tmp/doc-x.pdf", "doc-x.pdf", "Doc X")

    mock_all_stores["vector"].delete_by_doc.assert_called_once_with("doc-x")
    mock_all_stores["keyword"].delete_by_doc.assert_called_once_with("doc-x")
    mock_all_stores["figure"].delete_by_doc.assert_called_once_with("doc-x")
    mock_ledger.set_status.assert_called_with("doc-x", "doc-x.pdf", "failed", "corrupt PDF")



# --- slug/title derivation --------------------------------------------------
#
# Real gap found in review: doc_id was a plain uuid4 with no relation to the
# uploaded filename (unreadable in logs), and the raw filename was passed
# straight through as the citation-facing title, underscores and all.

def test_slugify_lowercases_and_hyphenates():
    assert _slugify("Employee Handbook") == "employee-handbook"


def test_slugify_collapses_non_alnum_runs():
    assert _slugify("2024__Benefits...Guide!!") == "2024-benefits-guide"


def test_slugify_strips_leading_and_trailing_hyphens():
    assert _slugify("--weird--name--") == "weird-name"


def test_slugify_caps_length():
    long_name = "a" * 100
    assert len(_slugify(long_name)) <= 40


def test_slugify_of_an_empty_or_symbols_only_string_has_a_fallback():
    assert _slugify("") == "document"
    assert _slugify("!!!") == "document"


def test_title_from_filename_replaces_separators_and_title_cases():
    assert _title_from_filename("employee_handbook-2024") == "Employee Handbook 2024"


def test_title_from_filename_of_a_single_word():
    assert _title_from_filename("handbook") == "Handbook"


# --- upload storage layout and settings integration ------------------------

def test_upload_stores_the_file_under_its_original_name(mock_ledger):
    with patch("app.api.documents.run_ingestion_task") as mock_task:
        client.post("/documents", files={"file": ("Employee_Handbook.pdf", FAKE_PDF_BYTES, "application/pdf")})

    # background_tasks.add_task(run_ingestion_task, doc_id, str(file_path), filename, title)
    call_args = mock_task.call_args
    doc_id, path, filename, title = call_args[0] if call_args.args else call_args.kwargs.values()

    # The on-disk path's basename is the real uploaded filename, not a
    # doc_id-prefixed internal name - that's what ingest_document derives
    # source_filename (shown in citations) from.
    from pathlib import Path
    assert Path(path).name == "Employee_Handbook.pdf"
    assert doc_id.startswith("employee-handbook-")
    assert title == "Employee Handbook"


def test_upload_sanitizes_a_path_traversal_filename(mock_ledger):
    """Real vulnerability found in review: the client-supplied filename was
    joined onto the storage directory with no sanitization, so a filename
    like "../../../../etc/passwd.pdf" would construct a write path outside
    data/raw_docs/. Path(filename).name strips any directory components."""
    with patch("app.api.documents.run_ingestion_task") as mock_task:
        client.post(
            "/documents",
            files={"file": ("../../../../etc/passwd.pdf", FAKE_PDF_BYTES, "application/pdf")},
        )

    call_args = mock_task.call_args
    doc_id, path, filename, title = call_args[0] if call_args.args else call_args.kwargs.values()

    from pathlib import Path
    assert filename == "passwd.pdf"
    assert Path(path).name == "passwd.pdf"
    assert ".." not in Path(path).parts


def test_upload_two_files_with_the_same_name_get_distinct_doc_ids(mock_ledger):
    with patch("app.api.documents.run_ingestion_task") as mock_task:
        client.post("/documents", files={"file": ("handbook.pdf", FAKE_PDF_BYTES, "application/pdf")})
        client.post("/documents", files={"file": ("handbook.pdf", FAKE_PDF_BYTES, "application/pdf")})

    doc_ids = {call.args[0] for call in mock_task.call_args_list}
    assert len(doc_ids) == 2


def test_upload_rejects_a_file_over_the_configured_limit(mock_ledger):
    with patch("app.api.documents.settings") as mock_settings:
        mock_settings.max_document_size_mb = 0  # any non-empty body exceeds a 0MB limit
        response = client.post("/documents", files={"file": ("test.pdf", FAKE_PDF_BYTES, "application/pdf")})

    assert response.status_code == 413
    assert "0MB" in response.json()["detail"]


def test_upload_within_the_configured_limit_succeeds(mock_ledger):
    with patch("app.api.documents.settings") as mock_settings, patch("app.api.documents.run_ingestion_task"):
        mock_settings.max_document_size_mb = 200
        response = client.post("/documents", files={"file": ("test.pdf", FAKE_PDF_BYTES, "application/pdf")})

    assert response.status_code == 200


def test_get_document_warnings():
    with patch("app.config.get_log_store") as mock_log_store:
        mock_log_store.return_value.get_ingestion_warnings.return_value = [
            {"warning_type": "table_summary_failed", "details": "error", "created_at": "2026-09-09 10:00:00"}
        ]
        response = client.get("/documents/doc1/warnings")
        assert response.status_code == 200
        data = response.json()
        assert data["doc_id"] == "doc1"
        assert len(data["warnings"]) == 1
        assert data["warnings"][0]["warning_type"] == "table_summary_failed"


# --- file streaming / download ----------------------------------------------

def test_get_document_file_returns_404_if_not_exists():
    with patch("app.config.get_raw_document_store") as mock_store:
        from unittest.mock import AsyncMock
        mock_store.return_value.exists = AsyncMock(return_value=False)
        response = client.get("/documents/doc-123/file")
        assert response.status_code == 404


def test_get_document_file_redirects_if_presigned_url_available():
    with patch("app.config.get_raw_document_store") as mock_store:
        from unittest.mock import AsyncMock
        mock_store.return_value.exists = AsyncMock(return_value=True)
        mock_store.return_value.presigned_url = AsyncMock(return_value="https://s3.example.com/doc-123.pdf")
        
        # TestClient automatically follows redirects by default, so we disable it
        response = client.get("/documents/doc-123/file", follow_redirects=False)
        assert response.status_code == 307
        assert response.headers["location"] == "https://s3.example.com/doc-123.pdf"


def test_get_document_file_streams_otherwise():
    with patch("app.config.get_raw_document_store") as mock_store:
        from unittest.mock import AsyncMock
        mock_store.return_value.exists = AsyncMock(return_value=True)
        mock_store.return_value.presigned_url = AsyncMock(return_value=None)
        
        async def fake_stream(_):
            yield b"fake"
            yield b" pdf bytes"
            
        mock_store.return_value.open_stream = fake_stream
        
        response = client.get("/documents/doc-123/file")
        assert response.status_code == 200
        assert response.headers["content-type"] == "application/pdf"
        assert response.headers["content-disposition"] == "inline"
        assert response.content == b"fake pdf bytes"
