import re
from collections import Counter

import pandas as pd


def _clean_cell(text: str | None) -> str:
    return re.sub(r"\s+", " ", text or "").strip()


def _build_sparse_grid(table_data) -> list[list[str]]:
    """One entry per real cell, placed at its start position only - a
    colspan/rowspan cell's text appears once, not duplicated across every
    position it visually covers (unlike table.export_to_dataframe())."""
    grid = [["" for _ in range(table_data.num_cols)] for _ in range(table_data.num_rows)]
    for cell in table_data.table_cells:
        text = _clean_cell(cell.text)
        if not text:
            continue
        row, col = cell.start_row_offset_idx, cell.start_col_offset_idx
        # A cell whose offsets fall outside the declared grid would raise
        # IndexError and fail the whole document parse. Docling's num_rows/
        # num_cols and its cell offsets come from different stages of the
        # table model, so they aren't guaranteed to agree; dropping the stray
        # cell costs one value, crashing costs the document.
        if 0 <= row < table_data.num_rows and 0 <= col < table_data.num_cols:
            grid[row][col] = text
    return grid


def _find_column_groups(table_data) -> list[tuple[int, int]]:
    """Real-world tables often don't mark true <th> headers, so
    `column_header` on cells isn't reliable, and a table can have several
    stacked header levels (a wide super-header above the real sub-header) -
    picking "the" header row breaks on those.

    Instead: group rows by their exact set of (start_col, end_col)
    boundaries and take the most frequent one. Real data rows share a
    consistent structure and vastly outnumber one-off header/spacer rows,
    so the majority shape reliably represents the table's true column
    layout - independent of which row is or isn't "the header"."""
    rows: dict[int, list[tuple[int, int]]] = {}
    for cell in table_data.table_cells:
        rows.setdefault(cell.start_row_offset_idx, []).append((cell.start_col_offset_idx, cell.end_col_offset_idx))

    shape_counts = Counter(tuple(sorted(cells)) for cells in rows.values())
    if not shape_counts:  # a table with no cells at all - most_common(1) is empty
        return []
    most_common_shape, _ = shape_counts.most_common(1)[0]
    return list(most_common_shape)


def clean_table_rows(table) -> list[list[str]]:
    """Return a clean 2D grid: row 0 is the header, remaining rows are data.
    Columns/rows that are blank across the board are dropped."""
    table_data = table.data
    grid = _build_sparse_grid(table_data)
    groups = _find_column_groups(table_data)

    merged = [["".join(row[s:e]) for s, e in groups] for row in grid]

    keep_cols = [j for j in range(len(groups)) if any(row[j] for row in merged)]
    merged = [[row[j] for j in keep_cols] for row in merged]
    merged = [row for row in merged if any(row)]
    return merged


# Matches both consecutive dot leaders ("..........") and space-separated
# ones (". . . . ."). Confirmed live: two different real PDFs render the
# same visual dot-leader concept as text differently - a benefits guide
# used the consecutive form, a Valve handbook used the spaced form. Neither
# alone would have caught both.
_DOT_LEADER_RE = re.compile(r"(?:\.\s*){4,}")


def _looks_like_table_of_contents(rows: list[list[str]]) -> bool:
    """DocLayNet occasionally misclassifies a table-of-contents page (dot
    leaders connecting an entry to a page number, e.g. "Medical Plans
    .......... 5") as a real table - confirmed live on two independent real
    PDFs (a benefits guide and an employee handbook), so this isn't a
    one-off fluke worth ignoring. A real data table's cells essentially
    never contain a run of 4+ dots; a ToC's overwhelmingly do."""
    cells = [cell for row in rows for cell in row if cell]
    if not cells:
        return False
    dot_leader_count = sum(1 for cell in cells if _DOT_LEADER_RE.search(cell))
    return dot_leader_count / len(cells) > 0.3


# The row-consuming half of this module takes an already-cleaned grid rather
# than a Docling table, so a caller processing one table can call
# clean_table_rows() once and feed both functions - it used to run the full
# sparse-grid + column-grouping pass twice per table, once for the markdown
# and again for the labels. The table-taking wrappers below are kept for
# callers that only need one of the two.


def rows_to_markdown(rows: list[list[str]]) -> str:
    if len(rows) < 2 or _looks_like_table_of_contents(rows):
        return ""

    header, body = rows[0], rows[1:]
    df = pd.DataFrame(body, columns=[h or f"col_{i}" for i, h in enumerate(header)])
    return df.to_markdown(index=False)


def row_labels_from_rows(rows: list[list[str]]) -> list[str]:
    """First-column values from each data row (e.g. "Employee only",
    "1-5 years of service"). A one-sentence table summary can easily omit a
    specific line item a table actually contains - these labels get appended
    to what's embedded so exact-term (BM25) search can still find the table
    even when the summary's semantic gist misses it."""
    if len(rows) < 2:
        return []

    labels = [row[0] for row in rows[1:] if row[0]]
    # de-dupe while preserving order
    return list(dict.fromkeys(labels))


def table_to_markdown(table, doc_id: str = "") -> str:
    has_headers = any(getattr(cell, "column_header", False) for cell in table.data.table_cells)
    if has_headers and hasattr(table, "export_to_markdown"):
        try:
            md = table.export_to_markdown()
            if md and md.strip():
                return md
        except Exception as e:
            from app.config import get_log_store
            get_log_store().log_ingestion_warning(doc_id, "table_export_to_markdown_failed", f"error={e}")
    return rows_to_markdown(clean_table_rows(table))


def extract_row_labels(table, doc_id: str = "") -> list[str]:
    has_headers = any(getattr(cell, "column_header", False) for cell in table.data.table_cells)
    if has_headers and hasattr(table, "export_to_dataframe"):
        try:
            df = table.export_to_dataframe()
            if df is not None and not df.empty:
                labels = [str(x) for x in df.iloc[:, 0] if pd.notna(x) and str(x).strip()]
                return list(dict.fromkeys(labels))
        except Exception as e:
            from app.config import get_log_store
            get_log_store().log_ingestion_warning(doc_id, "table_export_to_dataframe_failed", f"error={e}")
    return row_labels_from_rows(clean_table_rows(table))
