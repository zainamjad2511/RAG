import re

# Matches explicit numbered cross-references in narrative text - "Table 2",
# "Fig. 3", "slide 9", "Table 1.4", "Fig 2-2".
#
# How well this works is entirely a property of the source document. Prose
# that refers to assets by a scheme other than a plain number (e.g. "Note 13")
# doesn't match. We have expanded this to catch compound numbers (e.g., 2-2)
# but we do not yet have the mapping to map them to our 0-indexed extraction
# IDs. They are safely caught but skipped until a mapping system is built.
from app.providers.documentparser.base import ParsedTable, ParsedFigure

REFERENCE_RE = re.compile(r"\b(table|figure|slide|fig\.?|tab\.?)\s+(\d+(?:[-.]\d+)?)", re.IGNORECASE)
CAPTION_NUMBER_RE = re.compile(r"^(?:table|figure|slide|fig\.?|tab\.?)\s*(\d+(?:[-.]\d+)?)\b", re.IGNORECASE)

def build_asset_mapping(assets: list[ParsedTable] | list[ParsedFigure]) -> dict[str, str]:
    """Extract source document numbers (e.g. '2-2', '3.1') from asset captions and map them to our internal 0-indexed asset IDs.
    If a caption doesn't contain a number, it defaults to the 1-indexed occurrence order.
    """
    mapping = {}
    for i, asset in enumerate(assets):
        # Default positional mapping (1-indexed)
        mapping[str(i + 1)] = asset.id
        
        # If caption explicitly numbers it (e.g. "Figure 2-2: ..."), map that too
        if asset.caption:
            match = CAPTION_NUMBER_RE.search(asset.caption)
            if match:
                mapping[match.group(1)] = asset.id
                
    return mapping


def find_referenced_ids(
    text: str, table_mapping: dict[str, str], figure_mapping: dict[str, str]
) -> tuple[set[str], set[str]]:
    """Resolve "Table N"/"Figure N"/"slide N" mentions in `text` to real
    asset ids already known for this document. Never invents an id - a
    number outside this document's actual asset range, or a reference to a
    document that simply doesn't number things this way, is silently
    ignored rather than guessed at. Numbering in source text is 1-indexed;
    our ids are 0-indexed extraction order.
    """
    table_refs: set[str] = set()
    figure_refs: set[str] = set()

    for kind, num in REFERENCE_RE.findall(text):
        kind_normalized = kind.lower().replace(".", "")
        is_table = kind_normalized in ("table", "tab")

        if is_table:
            if num in table_mapping:
                table_refs.add(table_mapping[num])
        else:  # figure, fig, slide
            if num in figure_mapping:
                figure_refs.add(figure_mapping[num])

    return table_refs, figure_refs
