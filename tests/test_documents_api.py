import pytest
from fastapi import FastAPI
from fastapi.testclient import TestClient
from unittest.mock import MagicMock, patch

from app.api.documents import router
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

def test_upload_non_pdf():
    response = client.post("/documents", files={"file": ("test.txt", b"Hello", "text/plain")})
    assert response.status_code == 400
    assert "Only PDF files" in response.json()["detail"]

def test_upload_success(mock_ledger):
    response = client.post("/documents", files={"file": ("test.pdf", b"Hello", "application/pdf")})
    assert response.status_code == 200
    data = response.json()
    assert data["filename"] == "test.pdf"
    assert data["status"] == "processing"
    
    # TestClient runs BackgroundTasks synchronously, so it might be called twice (processing, then failed due to bad PDF)
    assert mock_ledger.set_status.call_count >= 1
    # The first call should be "processing"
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

