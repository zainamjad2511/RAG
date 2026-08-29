from app.ingestion.status import StatusLedger, UploadStatus

def test_status_ledger():
    ledger = StatusLedger()
    
    ledger.set_status("doc-1", "test.pdf", "processing")
    assert ledger.get("doc-1") == UploadStatus("doc-1", "test.pdf", "processing", None)
    
    ledger.set_status("doc-1", "test.pdf", "failed", "Error msg")
    assert ledger.get("doc-1") == UploadStatus("doc-1", "test.pdf", "failed", "Error msg")
    
    ledger.set_status("doc-2", "test2.pdf", "ready")
    
    all_status = ledger.get_all()
    assert len(all_status) == 2
