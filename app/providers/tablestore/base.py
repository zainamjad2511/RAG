from abc import ABC, abstractmethod
from dataclasses import dataclass


@dataclass
class TableRecord:
    id: str
    doc_id: str  # e.g. "AAPL-10-K-0000320193-25-000079"
    markdown: str
    summary: str
    # Source page, when the parser can supply one (see
    # docs/multimodal-ingestion-architecture.md §5.1) - needed to resolve a
    # ref_table_id citation back to "Source: filename, page N" even when
    # this table isn't the chunk directly retrieved.
    page_no: int | None = None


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
