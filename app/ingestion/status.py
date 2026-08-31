from dataclasses import dataclass
from typing import Literal

@dataclass
class UploadStatus:
    doc_id: str
    filename: str
    status: Literal["processing", "ready", "failed"]
    error: str | None = None

class StatusLedger:
    def __init__(self):
        self._status: dict[str, UploadStatus] = {}

    def set_status(self, doc_id: str, filename: str, status: Literal["processing", "ready", "failed"], error: str | None = None):
        self._status[doc_id] = UploadStatus(doc_id=doc_id, filename=filename, status=status, error=error)

    def get_all(self) -> list[UploadStatus]:
        return list(self._status.values())

    def get(self, doc_id: str) -> UploadStatus | None:
        return self._status.get(doc_id)

    def remove(self, doc_id: str):
        if doc_id in self._status:
            del self._status[doc_id]

_ledger = StatusLedger()

def get_status_ledger() -> StatusLedger:
    return _ledger
