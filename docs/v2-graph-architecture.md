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

    class QR,ORCH,RET,RERANK,EVAL,GEN,RETRY,FALLBACK done
    class LOG pending
```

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
| Log to LogStore (history + request_logs) | — | ⬜ Interface + SQLite impl built (`app/providers/logstore/`), not yet called from the graph |
| Full graph wiring | `app/graph/build_graph.py` | ✅ Built, live-verified — all 3 routing paths confirmed end-to-end: RAG success, no-RAG conversational, retry-exhausted fallback |

**Known quality gap found during end-to-end testing** (not a graph-wiring bug): the Orchestrator misclassified a clearly factual question ("Tesla exact vehicle production number for Q2 2025") as not needing retrieval, causing the LLM to answer from its own assumptions instead of retrieving. The graph itself behaved correctly given that decision - this is a prompt/model quality issue to revisit later (V5 eval territory, or the orchestrator guardrail improvement discussed earlier), not something to fix by changing the graph structure.

Remaining before V2 is fully done: wire `LogStore` calls into the graph/`/chat` (history read/write, request performance logging), then swap `/chat` from V1's linear pipeline to invoking this graph.
