import re

# Matches explicit numbered cross-references in narrative text - "Table 2",
# "Fig. 3", "slide 9", "Table 1.4", "Fig 2-2".
#
# How well this works is entirely a property of the source document. Prose
# that refers to assets by a scheme other than a plain number (e.g. "Note 13")
# doesn't match. We have expanded this to catch compound numbers (e.g., 2-2)
# but we do not yet have the mapping to map them to our 0-indexed extraction
# IDs. They are safely caught but skipped until a mapping system is built.
REFERENCE_RE = re.compile(r"\b(table|figure|slide|fig\.?|tab\.?)\s+(\d+(?:[-.]\d+)?)", re.IGNORECASE)


def find_referenced_ids(
    text: str, doc_id: str, known_table_ids: set[str], known_figure_ids: set[str]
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

        try:
            index = int(num) - 1
        except ValueError:
            # We matched a complex number like "2-2" or "3.1".
            # We don't yet have a system to map these source-document numbers 
            # to our 0-indexed extraction order. For now, we skip linking it.
            continue
            
        if is_table:
            candidate = f"{doc_id}-table-{index}"
            if candidate in known_table_ids:
                table_refs.add(candidate)
        else:  # figure, fig, slide
            candidate = f"{doc_id}-figure-{index}"
            if candidate in known_figure_ids:
                figure_refs.add(candidate)

    return table_refs, figure_refs
