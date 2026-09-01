import io
from pathlib import Path

from docling.datamodel.base_models import InputFormat
from docling.datamodel.pipeline_options import PdfPipelineOptions
from docling.document_converter import DocumentConverter, PdfFormatOption
from docling_core.types.doc.document import PictureItem, SectionHeaderItem, TableItem, TextItem

from app.ingestion.table_handler import clean_table_rows, row_labels_from_rows, rows_to_markdown
from app.providers.documentparser.base import (
    CorruptedDocumentError,
    DocumentParseError,
    DocumentParser,
    DocumentTooLargeError,
    NoTextLayerError,
    ParsedDocument,
    ParsedFigure,
    ParsedTable,
    TextBlock,
)

# generate_picture_images=True is the PDF-pipeline equivalent of HTML's
# enable_local_fetch/fetch_images backend options - without it, every
# PictureItem.image comes back None (same failure mode hit during the V4
# HTML build, now guarded against from the start for PDF).
#
# do_ocr=False: OCR fallback for scanned/no-text-layer PDFs is explicit
# Track 2 scope (see docs/multimodal-ingestion-architecture.md, §6.6) - not
# built here. Left at Docling's default (True), it triggers RapidOCR on any
# page it suspects might be scanned (confirmed live: a blank cover page
# with no text layer set off a full OCR pass, adding many CPU-bound minutes
# to a document that didn't need it at all). Real scanned PDFs still fail
# correctly via NoTextLayerError below, they just fail fast instead of
# after minutes of OCR work with no Track-2 handling for the result anyway.
_PDF_PIPELINE_OPTIONS = PdfPipelineOptions()
_PDF_PIPELINE_OPTIONS.generate_picture_images = True
_PDF_PIPELINE_OPTIONS.do_ocr = False

_CONVERTER = DocumentConverter(
    format_options={
        InputFormat.PDF: PdfFormatOption(pipeline_options=_PDF_PIPELINE_OPTIONS),
    }
)


def _caption_text(item, doc) -> str | None:
    """The document's own caption for a table/figure, if it has one.

    Must go through Docling's `caption_text(doc)`: `item.captions` is a list of
    `RefItem`, whose only field is `cref` - a pointer into the document, not
    text. Reading `.text` off those entries (the previous implementation)
    silently yielded None for *every* asset, so the "already has a caption"
    short-circuit in the ingestion driver never fired and all 97 assets in the
    demo corpus paid for an LLM or vision call they may not have needed.

    Defensive for the same reason as _provenance(): a caption is supplementary
    data, and a Docling schema change shouldn't be able to fail a whole parse.
    """
    try:
        return (item.caption_text(doc) or "").strip() or None
    except Exception:
        return None


def _provenance(item) -> tuple[int | None, tuple[float, float, float, float] | None]:
    """Best-effort extraction of Docling's page/bbox provenance. Defensive
    on purpose: provenance is supplementary data (citations, future
    highlight features), never something a schema mismatch should be
    allowed to crash parsing over."""
    prov = getattr(item, "prov", None)
    if not prov:
        return None, None
    p = prov[0]
    page_no = getattr(p, "page_no", None)
    bbox_obj = getattr(p, "bbox", None)
    bbox = None
    if bbox_obj is not None:
        try:
            bbox = (bbox_obj.l, bbox_obj.t, bbox_obj.r, bbox_obj.b)
        except AttributeError:
            bbox = None
    return page_no, bbox


class DoclingPdfParser(DocumentParser):
    """Seam 1 implementation for PDF, via Docling. Other formats (DOCX,
    PPTX, XLSX, HTML, images, audio) are separate implementations of the
    same DocumentParser contract - Track 2 scope, not built here."""

    def __init__(self, max_size_mb: int = 200):
        self.max_size_mb = max_size_mb

    def parse(self, path: str, doc_id: str) -> ParsedDocument:
        file_path = Path(path)
        if not file_path.exists():
            raise DocumentParseError(f"File not found: {path}")

        size_mb = file_path.stat().st_size / (1024 * 1024)
        if size_mb > self.max_size_mb:
            raise DocumentTooLargeError(f"{path} is {size_mb:.1f}MB, exceeds {self.max_size_mb}MB limit")

        try:
            result = _CONVERTER.convert(str(file_path))
        except Exception as e:
            raise CorruptedDocumentError(f"Docling failed to parse {path}: {e}") from e

        doc = result.document
        items = list(doc.iterate_items())

        text_blocks: list[TextBlock] = []
        tables: list[ParsedTable] = []
        figures: list[ParsedFigure] = []

        recent_tables_with_asterisks: list[ParsedTable] = []

        for item, _level in items:
            if isinstance(item, TableItem):
                self._process_table_item(item, doc, doc_id, tables, text_blocks)
                if tables and "*" in tables[-1].markdown:
                    recent_tables_with_asterisks.append(tables[-1])
            elif isinstance(item, PictureItem):
                self._process_picture_item(item, doc, doc_id, figures, text_blocks)
            elif isinstance(item, SectionHeaderItem):
                self._process_section_header_item(item, text_blocks)
            elif isinstance(item, TextItem):
                self._process_text_item(item, text_blocks)
                text = item.text.strip()
                if text.startswith("*") and recent_tables_with_asterisks:
                    recent_table = recent_tables_with_asterisks[-1]
                    page_no, _ = _provenance(item)
                    if page_no == recent_table.page_no:
                        recent_table.markdown += f"\n\nFootnote: {text}"

        full_text = "\n".join(b.text for b in text_blocks)
        if not full_text.strip() and not tables and not figures:
            raise NoTextLayerError(
                f"{path} yielded no extractable text, tables, or figures - "
                "likely a scanned PDF with no text layer (OCR fallback not yet implemented)"
            )

        return ParsedDocument(text=full_text, text_blocks=text_blocks, tables=tables, figures=figures)

    def _process_table_item(
        self, item: TableItem, doc, doc_id: str, tables: list[ParsedTable], text_blocks: list[TextBlock]
    ) -> None:
        # One clean pass over the table, feeding both the markdown and the
        # row labels - they used to re-derive the same grid independently.
        rows = clean_table_rows(item)
        markdown = rows_to_markdown(rows)
        if not markdown:
            return
        page_no, bbox = _provenance(item)
        table_id = f"{doc_id}-table-{len(tables)}"
        caption_text = _caption_text(item, doc)

        tables.append(
            ParsedTable(
                id=table_id,
                markdown=markdown,
                row_labels=row_labels_from_rows(rows),
                caption=caption_text,
                page_no=page_no,
                bbox=bbox,
            )
        )
        text_blocks.append(TextBlock(text=f"[TABLE:{table_id}]", page_no=page_no))

    def _process_picture_item(
        self, item: PictureItem, doc, doc_id: str, figures: list[ParsedFigure], text_blocks: list[TextBlock]
    ) -> None:
        if item.image is None:
            return
        page_no, bbox = _provenance(item)
        buf = io.BytesIO()
        item.image.pil_image.save(buf, format="PNG")
        figure_id = f"{doc_id}-figure-{len(figures)}"
        caption_text = _caption_text(item, doc)

        figures.append(
            ParsedFigure(
                id=figure_id,
                image=buf.getvalue(),
                mime_type="image/png",
                transcript=None,
                caption=caption_text,
                page_no=page_no,
                bbox=bbox,
            )
        )
        text_blocks.append(TextBlock(text=f"[FIGURE:{figure_id}]", page_no=page_no))

    def _process_section_header_item(self, item: SectionHeaderItem, text_blocks: list[TextBlock]) -> None:
        # Checked before TextItem: SectionHeaderItem is a subclass
        # of TextItem, so this branch must come first or headings
        # silently fall through as plain text.
        text = item.text.strip()
        if not text:
            return
        page_no, _bbox = _provenance(item)
        text_blocks.append(TextBlock(text=text, page_no=page_no, is_heading=True))

    def _process_text_item(self, item: TextItem, text_blocks: list[TextBlock]) -> None:
        text = item.text.strip()
        if not text:
            return
        page_no, _bbox = _provenance(item)
        text_blocks.append(TextBlock(text=text, page_no=page_no))
