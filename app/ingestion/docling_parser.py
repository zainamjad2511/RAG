from dataclasses import dataclass

from docling.document_converter import DocumentConverter
from docling_core.types.doc.document import TableItem, TextItem

from app.ingestion.table_handler import extract_row_labels, table_to_markdown


@dataclass
class ParsedTable:
    id: str
    markdown: str
    row_labels: list[str]


@dataclass
class ParsedFiling:
    text: str  # narrative text, with "[TABLE:<id>]" placeholders where tables occurred
    tables: list[ParsedTable]


def parse_filing_with_tables(path: str, doc_id: str) -> ParsedFiling:
    converter = DocumentConverter()
    result = converter.convert(path)
    doc = result.document

    text_parts: list[str] = []
    tables: list[ParsedTable] = []

    for item, _level in doc.iterate_items():
        if isinstance(item, TableItem):
            markdown = table_to_markdown(item)
            if not markdown:
                continue  # tiny/boilerplate tables clean_table_rows() drops entirely
            # doc_id-prefixed so ids stay globally unique across the whole
            # corpus, not just within one filing.
            table_id = f"{doc_id}-table-{len(tables)}"
            tables.append(ParsedTable(id=table_id, markdown=markdown, row_labels=extract_row_labels(item)))
            text_parts.append(f"[TABLE:{table_id}]")
        elif isinstance(item, TextItem):
            text = item.text.strip()
            if text:
                text_parts.append(text)
        # PictureItem and other types are out of scope here - V4's job.

    return ParsedFiling(text="\n".join(text_parts), tables=tables)
