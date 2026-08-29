"""
Demo ingestion driver (Track 1, Phase 5)

Usage: python -m scripts.ingest_demo
"""

import asyncio
import logging
import time

from app.config import get_vision_provider
from app.ingestion.pipeline import ingest_document

logging.basicConfig(level=logging.INFO)

DEMO_DOCS = [
    {"doc_id": "valve-handbook", "path": "data/demo_docs/valve_employee_handbook.pdf", "title": "Valve Employee Handbook"},
    {"doc_id": "benefits-guide", "path": "data/demo_docs/benefits_guide.pdf", "title": "SSM Health Benefits Guide"},
]


async def main() -> None:
    # Fail fast if the vision provider isn't configured, rather than
    # discovering it 3 minutes into a parse.
    get_vision_provider()

    t_start = time.time()
    total_chunks = 0
    for doc_info in DEMO_DOCS:
        print(f"{doc_info['doc_id']}:")
        t0 = time.time()
        n_chunks, n_tables, n_figures = await ingest_document(
            doc_id=doc_info["doc_id"],
            path=doc_info["path"],
            title=doc_info["title"],
        )
        total_chunks += n_chunks
        print(f"  -> {n_chunks} chunks ({n_tables} tables, {n_figures} figures) in {time.time() - t0:.1f}s\n")

    print(f"Ingested {total_chunks} chunks from {len(DEMO_DOCS)} documents in {time.time() - t_start:.1f}s")


if __name__ == "__main__":
    asyncio.run(main())
