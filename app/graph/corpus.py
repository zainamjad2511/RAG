"""A short, human-readable description of what's currently in the document
library, for nodes that need to reason about coverage rather than content.

This exists because of a specific, observed failure. The orchestrator decides
whether a question needs retrieval at all, and with no idea what the library
holds it treated narrative questions as general knowledge - measured at 4/5
runs for "What is the deal with the desks at Valve?". Retrieval never ran, and
the generator answered from the model's own pretrained knowledge with no
sources, inventing details about a document the system had actually ingested.
Telling it "there is a Valve Employee Handbook in here" is what makes that
question obviously answerable from documents.

The document list is derived from what's actually in the vector store, not
hand-maintained, so it can't drift out of sync with what's ingested.
"""

import time

from app.config import get_vector_store, settings

# Rebuilt at most this often. Ingestion normally runs as a separate process
# from the API, so a long-lived server would otherwise describe the library
# as it looked at boot forever. A few minutes of staleness is harmless - the
# consequence is one retrieval decision made against a slightly old list.
_CACHE_TTL_S = 300

_cache: tuple[float, str] | None = None

NO_DOCUMENTS = "The document library is currently empty - no documents have been ingested yet."


def _format(documents: list[dict]) -> str:
    if not documents:
        return NO_DOCUMENTS

    lines = [f"The document library contains {len(documents)} document(s):"]
    for doc in documents:
        title = doc.get("doc_title") or doc.get("source_filename") or doc["doc_id"]
        filename = doc.get("source_filename")
        lines.append(f'- "{title}"' + (f" ({filename})" if filename and filename != title else ""))
        # Per-document, LLM-generated at ingestion time - this is what lets
        # the orchestrator judge topic coverage confidently instead of
        # guessing from a title alone. None for documents ingested before
        # this existed, or where generation failed - just no extra line.
        if doc.get("doc_summary"):
            lines.append(f"  {doc['doc_summary']}")

    # An operator-written line about what the corpus is *about*. Titles alone
    # often don't convey topic ("2024 Guide.pdf" says nothing), and nobody but
    # the person who loaded the documents knows that.
    if settings.corpus_description:
        lines.append("")
        lines.append(f"What these documents cover: {settings.corpus_description}")

    return "\n".join(lines)


def corpus_summary(*, force_refresh: bool = False) -> str:
    """Cached description of the library. Never raises: a store that's
    unreachable or mid-rebuild must not take down the request, so it
    degrades to the empty-library text and lets retrieval decide."""
    global _cache

    now = time.monotonic()
    if not force_refresh and _cache is not None and now - _cache[0] < _CACHE_TTL_S:
        return _cache[1]

    try:
        summary = _format(get_vector_store().list_documents())
    except Exception:
        summary = NO_DOCUMENTS

    _cache = (now, summary)
    return summary


def reset_cache() -> None:
    """Drop the cached summary - for tests, and for a process that ingests
    and then serves in the same run."""
    global _cache
    _cache = None
