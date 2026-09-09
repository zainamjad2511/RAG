"""Table handling tests.

Two things matter here: DocLayNet misclassifies table-of-contents pages as
real tables (confirmed on both demo PDFs), and a malformed table must never
be able to fail a whole document parse.
"""

import pytest

from app.ingestion.table_handler import (
    _looks_like_table_of_contents,
    clean_table_rows,
    row_labels_from_rows,
    rows_to_markdown,
)


class Cell:
    def __init__(self, text, row, col, end_col=None):
        self.text = text
        self.start_row_offset_idx = row
        self.start_col_offset_idx = col
        self.end_col_offset_idx = end_col if end_col is not None else col + 1


class TableData:
    def __init__(self, cells, num_rows, num_cols):
        self.table_cells = cells
        self.num_rows = num_rows
        self.num_cols = num_cols


class Table:
    def __init__(self, cells, num_rows, num_cols):
        self.data = TableData(cells, num_rows, num_cols)


def grid_table(rows: list[list[str]]) -> Table:
    cells = [
        Cell(text, r, c)
        for r, row in enumerate(rows)
        for c, text in enumerate(row)
        if text
    ]
    return Table(cells, len(rows), max(len(r) for r in rows))


# --- table-of-contents rejection ----------------------------------------


def test_consecutive_dot_leaders_are_detected():
    rows = [["Medical Plans .......... 5"], ["Dental .......... 9"]]

    assert _looks_like_table_of_contents(rows)


def test_space_separated_dot_leaders_are_detected():
    """The two demo PDFs render the same visual dot leader differently -
    the benefits guide consecutive, the Valve handbook space-separated."""
    rows = [["Introduction . . . . . . . 3"], ["Culture . . . . . . 8"]]

    assert _looks_like_table_of_contents(rows)


def test_a_real_data_table_is_not_a_table_of_contents():
    rows = [["Tenure", "Accrual"], ["1-5 years", "0.0923"], ["5+ years", "0.1200"]]

    assert not _looks_like_table_of_contents(rows)


def test_a_decimal_number_is_not_a_dot_leader():
    rows = [["Rate", "Amount"], ["Accrual", "0.0923"], ["Premium", "12.50"]]

    assert not _looks_like_table_of_contents(rows)


def test_a_table_of_contents_produces_no_markdown():
    rows = [["Medical .......... 5"], ["Dental .......... 9"]]

    assert rows_to_markdown(rows) == ""


def test_empty_rows_are_not_a_table_of_contents():
    assert not _looks_like_table_of_contents([])


# --- markdown conversion ------------------------------------------------


def test_first_row_becomes_the_header():
    markdown = rows_to_markdown([["Tenure", "Days"], ["1-5 years", "24"]])

    assert "Tenure" in markdown
    assert "1-5 years" in markdown


def test_blank_headers_get_placeholder_names():
    markdown = rows_to_markdown([["Tenure", ""], ["1-5 years", "24"]])

    assert "col_1" in markdown


def test_a_single_row_is_not_a_table():
    assert rows_to_markdown([["just a header"]]) == ""


def test_no_rows_is_not_a_table():
    assert rows_to_markdown([]) == ""


# --- row labels ---------------------------------------------------------


def test_row_labels_are_the_first_column_of_each_data_row():
    labels = row_labels_from_rows([["Tenure", "Days"], ["1-5 years", "24"], ["5+ years", "30"]])

    assert labels == ["1-5 years", "5+ years"]


def test_row_labels_are_deduplicated_in_order():
    labels = row_labels_from_rows([["h"], ["a"], ["b"], ["a"]])

    assert labels == ["a", "b"]


def test_row_labels_skip_blanks():
    assert row_labels_from_rows([["h"], [""], ["real"]]) == ["real"]


def test_row_labels_of_a_headerless_table():
    assert row_labels_from_rows([["only"]]) == []


# --- malformed tables must not crash the parse --------------------------


def test_a_table_with_no_cells_does_not_raise():
    """_find_column_groups used to index most_common(1)[0] unconditionally,
    raising IndexError on an empty Counter and failing the whole document."""
    assert clean_table_rows(Table([], num_rows=0, num_cols=0)) == []


def test_a_cell_outside_the_declared_grid_is_dropped_not_fatal():
    """num_rows/num_cols and the cell offsets come from different stages of
    Docling's table model and aren't guaranteed to agree."""
    cells = [Cell("inside", 0, 0), Cell("way out", 99, 99)]

    rows = clean_table_rows(Table(cells, num_rows=1, num_cols=1))

    assert rows == [["inside"]]


def test_whitespace_in_cells_is_collapsed():
    rows = clean_table_rows(grid_table([["a  \n  b", "c"], ["d", "e"]]))

    assert rows[0][0] == "a b"


def test_fully_blank_columns_are_dropped():
    rows = clean_table_rows(grid_table([["a", "", "c"], ["d", "", "f"]]))

    assert rows == [["a", "c"], ["d", "f"]]


def test_fully_blank_rows_are_dropped():
    rows = clean_table_rows(grid_table([["a", "b"], ["", ""], ["c", "d"]]))

    assert rows == [["a", "b"], ["c", "d"]]


@pytest.mark.parametrize("text", [None, "", "   "])
def test_empty_cell_text_is_tolerated(text):
    rows = clean_table_rows(Table([Cell(text, 0, 0), Cell("real", 1, 0)], num_rows=2, num_cols=1))

    assert rows == [["real"]]


# --- smart export fallback logging --------------------------------------

from unittest.mock import patch
from app.ingestion.table_handler import table_to_markdown, extract_row_labels

class MockCell:
    def __init__(self, column_header=False):
        self.column_header = column_header

class MockTableDataWithHeader:
    table_cells = [MockCell(column_header=True)]
    num_rows = 1
    num_cols = 1

class MockTableWithExport:
    def __init__(self, should_fail=False):
        self.data = MockTableDataWithHeader()
        self.should_fail = should_fail
        
    def export_to_markdown(self):
        if self.should_fail:
            raise RuntimeError("docling md failed")
        return "| smart |\n|---|"
        
    def export_to_dataframe(self):
        if self.should_fail:
            raise RuntimeError("docling df failed")
        import pandas as pd
        return pd.DataFrame([["smart_label"]])

@patch("app.config.get_log_store")
def test_table_to_markdown_uses_smart_export_when_available(mock_log):
    table = MockTableWithExport(should_fail=False)
    assert table_to_markdown(table) == "| smart |\n|---|"
    mock_log.return_value.log_ingestion_warning.assert_not_called()

@patch("app.config.get_log_store")
@patch("app.ingestion.table_handler.clean_table_rows", return_value=[["fallback"]])
@patch("app.ingestion.table_handler.rows_to_markdown", return_value="fallback md")
def test_table_to_markdown_logs_and_falls_back_on_failure(mock_rtm, mock_ctr, mock_log):
    table = MockTableWithExport(should_fail=True)
    assert table_to_markdown(table, doc_id="doc1") == "fallback md"
    mock_log.return_value.log_ingestion_warning.assert_called_once()
    args = mock_log.return_value.log_ingestion_warning.call_args[0]
    assert args[0] == "doc1"
    assert args[1] == "table_export_to_markdown_failed"

@patch("app.config.get_log_store")
def test_extract_row_labels_uses_smart_export_when_available(mock_log):
    table = MockTableWithExport(should_fail=False)
    assert extract_row_labels(table) == ["smart_label"]
    mock_log.return_value.log_ingestion_warning.assert_not_called()

@patch("app.config.get_log_store")
@patch("app.ingestion.table_handler.clean_table_rows", return_value=[["fallback"]])
@patch("app.ingestion.table_handler.row_labels_from_rows", return_value=["fallback_label"])
def test_extract_row_labels_logs_and_falls_back_on_failure(mock_rlfr, mock_ctr, mock_log):
    table = MockTableWithExport(should_fail=True)
    assert extract_row_labels(table, doc_id="doc1") == ["fallback_label"]
    mock_log.return_value.log_ingestion_warning.assert_called_once()
    args = mock_log.return_value.log_ingestion_warning.call_args[0]
    assert args[0] == "doc1"
    assert args[1] == "table_export_to_dataframe_failed"
