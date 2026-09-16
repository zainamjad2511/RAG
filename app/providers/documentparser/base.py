from abc import ABC, abstractmethod
from dataclasses import dataclass, field


class DocumentParseError(Exception):
    """Base class for all document-parsing failures. Callers (the ingestion
    job) can catch this without knowing which concrete parser raised it."""


class UnsupportedFormatError(DocumentParseError):
    """Raised when no DocumentParser implementation exists for a detected
    format - not the same as a corrupted file of a supported format."""


class CorruptedDocumentError(DocumentParseError):
    """Raised when the file matches a supported format but can't actually
    be parsed (truncated, malformed, password-protected)."""


class NoTextLayerError(DocumentParseError):
    """Raised when a document parses structurally but yields no extractable
    text at all - the classic scanned-PDF-with-no-OCR case. Distinct from
    CorruptedDocumentError because the file itself is fine; it just needs an
    OCR-capable path this parser doesn't provide (Track 2 scope)."""


class DocumentTooLargeError(DocumentParseError):
    """Raised before parsing even starts, from a cheap file-size check -
    never let an oversized upload reach the (expensive) parsing step."""


@dataclass
class TextBlock:
    """One paragraph/heading-level unit of narrative text, with its source
    page preserved. `text` may contain [TABLE:<id>]/[FIGURE:<id>]
    placeholders at the position those assets occurred in the source
    document - same convention the chunker already expects."""

    text: str
    page_no: int | None = None
    is_heading: bool = False
    bbox: tuple[float, float, float, float] | None = None


@dataclass
class ParsedTable:
    id: str
    markdown: str
    row_labels: list[str]
    caption: str | None = None
    page_no: int | None = None
    bbox: tuple[float, float, float, float] | None = None


@dataclass
class ParsedFigure:
    id: str
    image: bytes
    mime_type: str
    # An exact text rendering of the figure, when the source format carries
    # one (PPTX speaker notes/alt text, HTML alt attributes). More reliable
    # than a vision caption for numbers, so figure_caption.py shifts the
    # vision model to visual framing when it's present. No parser populates
    # it today - DoclingPdfParser always passes None, since a PDF figure is
    # just an image - so the with-transcript path is Track 2's to exercise.
    transcript: str | None
    caption: str | None = None
    page_no: int | None = None
    bbox: tuple[float, float, float, float] | None = None


@dataclass
class ParsedDocument:
    """The seam-1 output contract every downstream ingestion step depends
    on - parser-agnostic by design (see docs/multimodal-ingestion-architecture.md).

    `text` is the flattened narrative string with asset placeholders, which
    FallbackChunker consumes. `text_blocks` carries the same content broken
    into page-tagged segments, in order - that's what HeadingAwareChunker
    needs to find section boundaries and to attach a source page to every
    chunk (see architecture doc §5.1).
    """

    text: str
    text_blocks: list[TextBlock] = field(default_factory=list)
    tables: list[ParsedTable] = field(default_factory=list)
    figures: list[ParsedFigure] = field(default_factory=list)


class DocumentParser(ABC):
    """Seam 1: raw uploaded file -> ParsedDocument. Concrete implementations
    are format-specific (DoclingPdfParser today; DOCX/PPTX/XLSX/HTML/image/
    audio implementations are Track 2 scope) but never leak that fact past
    this contract - nothing downstream should need to know which parser
    produced a given ParsedDocument."""

    @abstractmethod
    def parse(self, path: str, doc_id: str) -> ParsedDocument:
        """Parse the file at `path` into a ParsedDocument. `doc_id` is
        supplied by the caller (platform-assigned - tenant + upload id),
        never derived from the file itself."""
        raise NotImplementedError
