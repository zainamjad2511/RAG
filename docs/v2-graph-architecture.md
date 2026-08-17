# V2/V3 Agentic Loop — Graph & Pipeline Architecture

This tracks the LangGraph state machine (V2) and the table-aware ingestion
pipeline (V3) against the target architecture from the roadmap (+ the
RRF/hybrid-retrieval addition requested by senior). Update the diagrams every
time a node/stage is added, changed, or wired in.

**Green (solid)** = built and live-verified against real data.
**Gray (dashed)** = designed but not yet built.

## Query-time graph (V2)

```mermaid
flowchart TD
    Start([User Query]) --> QR[Query Rewriter]
    QR --> ORCH{Orchestrator:<br/>needs retrieval?}
    ORCH -->|No| GEN[Main Generator]
    ORCH -->|Yes| RET["Retrieve<br/>(Dense + BM25 + RRF Fusion, top_k=15)"]
    RET --> RERANK["Rerank<br/>(Cross-Encoder blended 50/50 with RRF score,<br/>cut to top_k=5)"]
    RERANK --> EVAL{"Relevance Evaluator:<br/>sufficient?<br/>(reads build_context() —<br/>raw tables injected, not summaries)"}
    EVAL -->|Yes| GEN["Main Generator<br/>(also reads build_context())"]
    EVAL -->|No, retries left| RETRY[Increment retry_count,<br/>re-rewrite query]
    RETRY --> QR
    EVAL -->|No, retries exhausted| FALLBACK[Fallback Response]
    GEN --> LOG[Log to LogStore<br/>history + performance]
    FALLBACK --> LOG
    LOG --> End([Response to user])

    classDef done fill:#4ade80,stroke:#166534,color:#052e16,stroke-width:2px
    classDef pending fill:#e5e7eb,stroke:#9ca3af,color:#374151,stroke-dasharray: 5 5

    class QR,ORCH,RET,RERANK,EVAL,GEN,RETRY,FALLBACK,LOG done
```

`app/graph/context.py` (`context_piece()` / `build_context()`) is the single
shared module both `evaluator_node` and `generator_node` call to turn a
retrieved chunk into LLM-ready text: a `table_summary` chunk's lossy summary
is swapped for the exact raw markdown table (from `TableStore`); a
`narrative` chunk that merely references a table keeps its own text and gets
the raw table appended after it. `build_context()` greedily includes
relevance-ordered pieces under a `max_words=2000` budget, since injecting
several full raw tables at once can overflow the active model's 4096-token
context limit. This module was split out specifically because the evaluator
and generator originally disagreed on what "the context" was — see Status
detail, item 2.

## Ingestion-time pipeline (V3 — table-aware)

```mermaid
flowchart TD
    HTML["primary-document.html<br/>(SEC filing)"] --> DOC["Docling DocumentConverter<br/>(docling_parser.py)"]
    DOC -->|TextItem| TXT[Narrative text stream<br/>with inline placeholders]
    DOC -->|TableItem| CLEAN["table_handler.py:<br/>clean_table_rows()<br/>(mode-based column grouping<br/>from table_cells row/col spans)"]
    CLEAN --> MD["table_to_markdown()<br/>-> exact markdown table"]
    MD --> PLACE["Insert [TABLE:doc_id-table-N]<br/>placeholder into text stream"]
    PLACE --> TXT
    MD --> RAW["TableStore.save()<br/>(raw markdown, keyed by table id)"]
    MD --> SUM["generate_table_summary()<br/>(table_summary.py — 1 LLM call/table,<br/>one-sentence description,<br/>instructed not to restate numbers)"]
    CLEAN --> LABELS["extract_row_labels()<br/>(first-column values from data rows)"]
    SUM --> EMBEDTXT["embed_text = summary +<br/>'This table includes rows for &lt;labels&gt;.'<br/>(prose, not a list — list form<br/>hurt reranker scoring)"]
    LABELS --> EMBEDTXT
    TXT --> CHUNK["chunk_text() (word-window split)<br/>strip placeholder, keep table_id in metadata"]
    EMBEDTXT --> EMBEDALL["Embed all chunks in one batch call<br/>(narrative + table_summary types)"]
    CHUNK --> EMBEDALL
    EMBEDALL --> UPSERT["Upsert to VectorStore (Chroma)<br/>+ KeywordStore (BM25)"]

    classDef done fill:#4ade80,stroke:#166534,color:#052e16,stroke-width:2px

    class HTML,DOC,TXT,CLEAN,MD,PLACE,RAW,SUM,LABELS,EMBEDTXT,CHUNK,EMBEDALL,UPSERT done
```

Two chunk types land in the vector/keyword stores per filing:
- **`narrative`** — plain chunked filing text; `table_id` metadata set only if
  a `[TABLE:...]` placeholder was stripped from that chunk (i.e. this chunk
  references a table).
- **`table_summary`** — the LLM summary + row-labels text described above,
  embedded so a query can match a table semantically or by exact line-item
  term; `table_id` metadata always set, and this chunk's `.text` is what
  `context_piece()` swaps out for the raw table at generation/evaluation
  time. **The raw table markdown itself is never embedded** — only its
  summary is, since raw tables don't embed well semantically; the exact
  table only re-enters the pipeline via `TableStore` lookup once a chunk is
  actually retrieved.

Run via `python -m scripts.ingest_v3` (`scripts/ingest_v3.py`). Currently
executed only against a single filing (AAPL 10-K) for validation; full
8-filing ingestion not yet run.

Every node is wrapped in `_instrumented(...)` at registration time in
`build_graph.py`, logging start/end/elapsed/output for each node on every
run (logger `agentic_rag.graph`) - this is what let us see per-node LLM
behavior directly rather than only a single end-to-end summary line.

## Status detail

| Node | File | Status |
|---|---|---|
| Query Rewriter | `app/graph/nodes/query_rewriter.py` | ✅ Built, live-verified (history-aware rewrite confirmed) |
| Orchestrator | `app/graph/nodes/orchestrator.py` | ✅ Built, live-verified (factual vs conversational routing confirmed) |
| Retrieve (dense + BM25 + RRF) | `app/graph/nodes/retrieve.py` | ✅ Built, live-verified (RRF math + real-corpus fusion confirmed) |
| Rerank | `app/graph/nodes/rerank.py` | ✅ Built, live-verified (cross-encoder reordering confirmed) |
| Document Relevance Evaluator | `app/graph/nodes/evaluator.py` | ✅ Built, live-verified (correctly flagged a known-weak Tesla numeric retrieval as insufficient, and a genuine JNJ match as sufficient) |
| Main Generator | `app/graph/nodes/generator.py` | ✅ Built, live-verified (grounded RAG answer + correct no-RAG conversational fallback, both confirmed) |
| Retry / fallback conditional edges | `app/graph/build_graph.py` | ✅ Built, live-verified (retry loop hit `max_retries`, fallback fired correctly on exhausted retries) |
| Log to LogStore (history + request_logs) | `app/api/chat.py` | ✅ Wired in, live-verified — multi-turn conversation confirmed working across two real requests sharing a `session_id` |
| Full graph wiring | `app/graph/build_graph.py` | ✅ Built, live-verified — all 3 routing paths confirmed end-to-end: RAG success, no-RAG conversational, retry-exhausted fallback |
| `/chat` runs the graph | `app/api/chat.py` | ✅ Done - replaced V1's linear pipeline entirely |
| Docling parser (table + text extraction) | `app/ingestion/docling_parser.py` | ✅ Built, live-verified against AAPL 10-K |
| Table cleaning (mode-based column grouping) | `app/ingestion/table_handler.py` | ✅ Built, live-verified — fixed a real multi-level-header bug on Apple's income statement |
| Table summary generation (LLM call/table) | `app/ingestion/table_summary.py` | ✅ Built, live-verified |
| TableStore (raw table persistence) | `app/providers/tablestore/sqlite_store.py` | ✅ Built, live-verified |
| Shared context builder (`context_piece`/`build_context`) | `app/graph/context.py` | ✅ Built, live-verified — fixed the evaluator/generator context-mismatch root-cause bug (item 4 below) |
| V3 ingest pipeline | `scripts/ingest_v3.py` | ✅ Built, live-verified on 1 filing (AAPL 10-K); full 8-filing corpus not yet ingested |

**V2 is functionally complete.** Issues found during end-to-end testing:
1. The Orchestrator misclassified a clearly factual question ("Tesla exact vehicle production number for Q2 2025") as not needing retrieval, causing the LLM to answer from its own assumptions instead of retrieving. The graph behaved correctly given that decision - this is prompt/model quality, deferred to the later logs-driven refinement pass.
2. A stray chunk from the V0 smoke test (`scripts/smoke_test_v0.py`) had polluted the production Chroma store (same default persist path), got retrieved for a real query, and crashed `/chat`'s response parsing since it lacked real ingestion metadata. **Fixed**: stray chunk deleted from the store, and the smoke test now uses an isolated persist path so it can never write into production data again.
3. Per-node logging revealed the retry loop was re-running retrieval+evaluation on an *identical* rewritten query every retry (the rewriter had no signal a previous attempt had failed), effectively just re-rolling the evaluator's non-deterministic verdict instead of genuinely diversifying the search. **Fixed**: `query_rewriter_node` now takes a distinct retry path, given the previous failed query and instructed to rephrase differently - confirmed live that each retry now produces a genuinely different query.

**V3 (table-aware ingestion) issues found and fixed, in the order they surfaced:**
4. Table summaries were too vague to retrieve on specific line items (e.g. a query for "diluted EPS" failed to match the income-statement table's summary, which never used that term). **Fixed**: embed the summary together with the table's row labels, phrased as a natural sentence ("This table includes rows for X, Y, Z.") rather than a list — list format was empirically found to hurt cross-encoder reranker scoring.
5. `retrieve_node`'s RRF fusion cut straight to `top_k=5`, so a correct chunk that only appeared in one of the two (dense/sparse) top-10 lists could lose the RRF ranking race before the reranker ever saw it. **Fixed**: widened RRF fusion to `top_k=15`, moved the final cut to `FINAL_TOP_K=5` inside `rerank_node`, after reranking.
6. Even inside the widened candidate pool, `bge-reranker-base` (general-purpose, not tuned for dense numeric SEC-filing text) scored the correct table chunk far below unrelated "financial-sounding" chunks. **Mitigated** (not fully solved): `rerank_node` blends the min-max-normalized cross-encoder score with the min-max-normalized RRF score, 50/50.
7. **Root cause of the "insufficient context" failures**: `evaluator_node` judged sufficiency using raw chunk text, which — for a chunk that only *referenced* a table — had its `[TABLE:id]` placeholder stripped at chunking time, leaving no actual numbers for the evaluator to see; meanwhile `generator_node` had its own separate table-injection logic and would have had everything it needed. The two nodes disagreed on what "the context" was. **Fixed**: extracted `context_piece()`/`build_context()` into the shared `app/graph/context.py`, used by both nodes.
8. After fix 7, injecting multiple full raw tables into one prompt could exceed the active model's 4096-token context limit. **Fixed**: `build_context()` takes a `max_words=2000` budget and greedily includes relevance-ordered pieces until it would be exceeded (always including at least the first piece).

After fixes 4-8, live re-testing against AAPL's 10-K produced correct, exactly-grounded answers (e.g. diluted EPS $7.46/$6.08/$6.13 for FY2025/24/23; Europe net sales $111,032/$101,328/$94,294) with zero hallucinated numbers across all tested questions — including correctly declining to answer when data genuinely wasn't present in the filing. One known coverage gap remains: a gross-margin-percentage question got a "sufficient" evaluator verdict but the generator declined to answer, traced to a separate, already-accepted cosmetic issue where a table's header-detection produces generic `col_1`/`col_2`/`col_3` names on a small number of tables.
