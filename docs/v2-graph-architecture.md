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

    class QR,ORCH,RET,RERANK,EVAL,GEN done
    class RETRY,FALLBACK,LOG pending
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
| Retry / fallback conditional edges | `app/graph/build_graph.py` | ⬜ Not started |
| Log to LogStore (history + request_logs) | — | ⬜ Interface + SQLite impl built (`app/providers/logstore/`), not yet called from the graph |
| Full graph wiring | `app/graph/build_graph.py` | ⬜ Not started — nodes are individually tested but not yet connected as a runnable `StateGraph` |

Note: right now each node above has been tested by calling it directly in isolation (or chained manually in a test script) — none of them are wired together as an actual LangGraph `StateGraph` yet. That wiring is `build_graph.py`, still pending.
