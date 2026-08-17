import io
from dataclasses import dataclass

from docling.datamodel.backend_options import HTMLBackendOptions
from docling.datamodel.base_models import InputFormat
from docling.document_converter import DocumentConverter, HTMLFormatOption
from docling_core.types.doc.document import PictureItem, TableItem, TextItem

from app.ingestion.table_handler import extract_row_labels, table_to_markdown

# Docling only detects *that* a picture exists by default - fetch_images
# (plus enable_local_fetch, since our sources are local files, not remote
# URLs) is required to get actual pixel data back on PictureItem.image.
# Confirmed live: without this, PictureItem.image is None for every figure.
_CONVERTER = DocumentConverter(
    format_options={
        InputFormat.HTML: HTMLFormatOption(
            backend_options=HTMLBackendOptions(enable_local_fetch=True, fetch_images=True)
        )
    }
)


@dataclass
class ParsedTable:
    id: str
    markdown: str
    row_labels: list[str]


@dataclass
class ParsedFigure:
    id: str
    image: bytes
    mime_type: str
    # Text immediately following this figure in the document (e.g. a
    # <figcaption>, or - as with SEC earnings-deck slide images - a hidden
    # accessibility-text transcript of the slide's content). When present,
    # this is presumably generated from the underlying data rather than
    # visually inferred, so it's a more reliable source of exact numbers
    # than a vision caption - confirmed live: a vision caption self-flagged
    # uncertainty reading a dense financial table off a slide image, where
    # the transcript had the same numbers plainly as text.
    transcript: str | None


@dataclass
class ParsedFiling:
    # narrative text, with "[TABLE:<id>]"/"[FIGURE:<id>]" placeholders where
    # tables/figures occurred
    text: str
    tables: list[ParsedTable]
    figures: list[ParsedFigure]


def parse_filing_with_tables(path: str, doc_id: str) -> ParsedFiling:
    result = _CONVERTER.convert(path)
    doc = result.document

    items = list(doc.iterate_items())
    text_parts: list[str] = []
    tables: list[ParsedTable] = []
    figures: list[ParsedFigure] = []

    i = 0
    while i < len(items):
        item, _level = items[i]
        if isinstance(item, TableItem):
            markdown = table_to_markdown(item)
            if not markdown:
                i += 1
                continue  # tiny/boilerplate tables clean_table_rows() drops entirely
            # doc_id-prefixed so ids stay globally unique across the whole
            # corpus, not just within one filing.
            table_id = f"{doc_id}-table-{len(tables)}"
            tables.append(ParsedTable(id=table_id, markdown=markdown, row_labels=extract_row_labels(item)))
            text_parts.append(f"[TABLE:{table_id}]")
            i += 1
        elif isinstance(item, PictureItem):
            if item.image is None:
                i += 1
                continue  # image failed to load/fetch - skip rather than caption a blank
            # Re-encoded to PNG via the PIL round-trip regardless of the
            # source format (Docling doesn't expose the original raw
            # bytes directly, only a PIL image) - lossless for this purpose.
            buf = io.BytesIO()
            item.image.pil_image.save(buf, format="PNG")
            figure_id = f"{doc_id}-figure-{len(figures)}"

            # Peek exactly one item ahead - conservative on purpose. A
            # greedy "consume every following TextItem" rule would work for
            # these slide decks (one transcript block per slide, strictly
            # alternating) but would wrongly swallow pages of unrelated
            # narrative in a document where a figure is just sitting inside
            # ordinary body text (e.g. the 10-Ks' stock-performance chart).
            transcript = None
            if i + 1 < len(items) and isinstance(items[i + 1][0], TextItem):
                candidate = items[i + 1][0].text.strip()
                transcript = candidate or None

            figures.append(
                ParsedFigure(id=figure_id, image=buf.getvalue(), mime_type="image/png", transcript=transcript)
            )
            text_parts.append(f"[FIGURE:{figure_id}]")
            i += 1
        elif isinstance(item, TextItem):
            text = item.text.strip()
            if text:
                text_parts.append(text)
            i += 1
        else:
            i += 1

    return ParsedFiling(text="\n".join(text_parts), tables=tables, figures=figures)
