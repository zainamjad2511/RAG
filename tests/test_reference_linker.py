from app.ingestion.reference_linker import find_referenced_ids, build_asset_mapping
from app.providers.documentparser.base import ParsedTable, ParsedFigure

def test_reference_linker_plain_and_compound_numbers():
    # Synthetic assets
    tables = [
        ParsedTable(id="doc1-table-0", markdown="", row_labels=[], caption="Table 1: Stuff", page_no=1, bbox=None),
        ParsedTable(id="doc1-table-1", markdown="", row_labels=[], caption="Table 2: More stuff", page_no=1, bbox=None)
    ]
    figures = [
        ParsedFigure(id="doc1-figure-0", image=b"", mime_type="", transcript=None, caption="Figure 2-1: Architecture", page_no=1, bbox=None),
        ParsedFigure(id="doc1-figure-1", image=b"", mime_type="", transcript=None, caption="Figure 2-2: Detail", page_no=1, bbox=None)
    ]
    
    table_mapping = build_asset_mapping(tables)
    figure_mapping = build_asset_mapping(figures)
    
    # 1-indexed fallback vs caption number
    assert table_mapping["1"] == "doc1-table-0"
    assert table_mapping["2"] == "doc1-table-1"
    assert figure_mapping["2-1"] == "doc1-figure-0"
    assert figure_mapping["2-2"] == "doc1-figure-1"
    
    text = "As shown in Table 2, the results match Fig. 2-2."
    t_refs, f_refs = find_referenced_ids(text, table_mapping, figure_mapping)
    
    assert "doc1-table-1" in t_refs
    assert "doc1-figure-1" in f_refs
    assert len(t_refs) == 1
    assert len(f_refs) == 1
