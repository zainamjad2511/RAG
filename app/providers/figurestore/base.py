from abc import ABC, abstractmethod
from dataclasses import dataclass


@dataclass
class FigureRecord:
    id: str
    doc_id: str
    image: bytes
    mime_type: str
    caption: str
    # Text extracted alongside the figure in the source document (e.g. an
    # accessibility transcript), when present - the authoritative source
    # for exact numbers, since the caption is vision-model-inferred and the
    # main answering LLM has no vision to cross-check it against.
    transcript: str | None
    # Source page, when the parser can supply one - same citation rationale
    # as TableRecord.page_no.
    page_no: int | None = None
    bbox: tuple[float, float, float, float] | None = None


class FigureStore(ABC):
    """Mirrors TableStore's role for figures: the caption is what gets
    embedded for retrieval (lossy, searchable), the raw image is kept here
    for whenever the figure itself needs to be shown or re-processed."""

    @abstractmethod
    def save(self, figure: FigureRecord) -> None:
        raise NotImplementedError

    @abstractmethod
    def get(self, figure_id: str) -> FigureRecord | None:
        raise NotImplementedError

    @abstractmethod
    def delete_by_doc(self, doc_id: str) -> None:
        """Remove every figure belonging to a document, so re-ingesting it
        can't leave assets from a previous run behind (see
        VectorStore.delete_by_doc)."""
        raise NotImplementedError
