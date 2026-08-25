import re

# Matches explicit numbered cross-references in narrative text - "Table 2",
# "Figure 3", "slide 9". SEC 10-K/10-Q prose almost never numbers tables
# this way (it refers to "Note 13" instead, which isn't traceable back to a
# specific table_id without also capturing each table's SEC note number -
# not currently extracted), but earnings-presentation decks number slides
# explicitly and reference them constantly in footnotes (confirmed live:
# JPM's deck has "see note 3 on slide 9" style references throughout).
REFERENCE_RE = re.compile(r"\b(table|figure|slide)\s+(\d+)", re.IGNORECASE)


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
        index = int(num) - 1
        if kind.lower() == "table":
            candidate = f"{doc_id}-table-{index}"
            if candidate in known_table_ids:
                table_refs.add(candidate)
        else:  # "figure" or "slide"
            candidate = f"{doc_id}-figure-{index}"
            if candidate in known_figure_ids:
                figure_refs.add(candidate)

    return table_refs, figure_refs
