from abc import ABC, abstractmethod
from dataclasses import dataclass


@dataclass
class TableRecord:
    id: str
    doc_id: str  # e.g. "AAPL-10-K-0000320193-25-000079"
    markdown: str
    summary: str


class TableStore(ABC):
    """Contract for persisting raw, structured tables keyed by id - so the
    exact table can be looked up and injected verbatim into a generation
    prompt, instead of relying on the (lossy) embedded summary text."""

    @abstractmethod
    def save(self, table: TableRecord) -> None:
        raise NotImplementedError

    @abstractmethod
    def get(self, table_id: str) -> TableRecord | None:
        raise NotImplementedError
