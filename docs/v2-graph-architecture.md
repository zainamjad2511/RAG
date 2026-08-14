# V2 Agentic Loop — Graph Architecture

This tracks the LangGraph state machine being built for V2, against the
target architecture from the roadmap (+ the RRF/hybrid-retrieval addition
requested by senior). Update the diagram every time a node is added, changed,
or wired into `build_graph.py`.

**Green (solid)** = node built and live-verified against real data.
**Gray (dashed)** = designed but not yet built.

```mermaid
flowchart TD
    Start([User Query]) --> QR[Query Rewriter]
    QR --> ORCH{Orchestrator:<br/>needs retrieval?}
    ORCH -->|No| GEN[Main Generator]
    ORCH -->|Yes| RET["Retrieve<br/>(Dense + BM25 + RRF Fusion)"]
    RET --> RERANK[Rerank<br/>Cross-Encoder]
    RERANK --> EVAL{Relevance Evaluator:<br/>sufficient?}
    EVAL -->|Yes| GEN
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

**V2 is functionally complete.** Issues found during end-to-end testing:
1. The Orchestrator misclassified a clearly factual question ("Tesla exact vehicle production number for Q2 2025") as not needing retrieval, causing the LLM to answer from its own assumptions instead of retrieving. The graph behaved correctly given that decision - this is prompt/model quality, deferred to the later logs-driven refinement pass.
2. A stray chunk from the V0 smoke test (`scripts/smoke_test_v0.py`) had polluted the production Chroma store (same default persist path), got retrieved for a real query, and crashed `/chat`'s response parsing since it lacked real ingestion metadata. **Fixed**: stray chunk deleted from the store, and the smoke test now uses an isolated persist path so it can never write into production data again.
3. Per-node logging revealed the retry loop was re-running retrieval+evaluation on an *identical* rewritten query every retry (the rewriter had no signal a previous attempt had failed), effectively just re-rolling the evaluator's non-deterministic verdict instead of genuinely diversifying the search. **Fixed**: `query_rewriter_node` now takes a distinct retry path, given the previous failed query and instructed to rephrase differently - confirmed live that each retry now produces a genuinely different query.
