# Complete Agentic RAG Architecture

End-to-end flow of the application as implemented (updated 2026-09-16).

> [!NOTE]
> This is the one-page diagram. The full write-up is in
> [docs/ARCHITECTURE.md](../docs/ARCHITECTURE.md). It covers every component,
> design decisions, known gaps, the engineering log and the project timeline.

> [!NOTE]
> **Models Used** (defaults in `app/config.py`, overridden by `.env`):
> *   **Embedding Model:** `BAAI/bge-small-en-v1.5` (local, CPU)
> *   **Reranker Model:** `BAAI/bge-reranker-base` (local cross-encoder)
> *   **Vision Model:** `gemini-3.5-flash-lite`, used only at ingestion time
>     to caption figures.
> *   **Main LLM:** set by `LLM_PROVIDER`. The current `.env` runs
>     `llama-3.1-8b-instruct-nvfp4` through the OpenAI-compatible provider on
>     a self-hosted server. `qwen2.5:7b` via Ollama is the other supported path.

```mermaid
flowchart TB
    classDef llm fill:#f9d0c4,stroke:#333,stroke-width:2px,color:black
    classDef db fill:#c4e1f9,stroke:#333,stroke-width:2px,color:black
    classDef process fill:#e1f9c4,stroke:#333,stroke-width:2px,color:black
    classDef user fill:#f9e1c4,stroke:#333,stroke-width:2px,color:black

    %% PHASE 1: INGESTION
    subgraph Ingestion["Phase 1: Ingestion Pipeline (background task)"]
        direction TB
        Upload[User Uploads PDF]:::user --> Validate{"Validate: magic bytes,<br/>size, pages, concurrency"}:::process
        Validate --> Docling["Docling Parser<br/>(page + bbox provenance)"]:::process
        Docling --> DocSum[LLM: Document Summary]:::llm
        Docling -->|Tables| HasCap{Native caption?}:::process
        Docling -->|Figures| HasCapF{Native caption?}:::process
        Docling -->|Text Blocks| Chunker{"Headings present?<br/>HeadingAware : Fallback"}:::process

        HasCap -->|No| TableSum[LLM: Table Summary + context]:::llm
        HasCap -->|Yes| SQLiteT
        HasCapF -->|No| FigCap[Vision: Caption + context]:::llm
        HasCapF -->|Yes| SQLiteF

        TableSum -->|Save Raw Markdown| SQLiteT[(SQLite: Table Store)]:::db
        FigCap -->|Save Image + Caption| SQLiteF[(SQLite: Figure Store)]:::db

        TableSum -->|Summary + row labels| Chunker
        FigCap -->|Captions| Chunker

        Chunker --> Linker["Reference Linker<br/>'Table 2' → asset id"]:::process
        Linker --> Embedder[Embedder: bge-small-en]:::process
        Embedder -->|Vectors + metadata| ChromaDB[(ChromaDB)]:::db
        Linker -->|Keywords| BM25[(BM25)]:::db
        DocSum -->|doc_summary metadata| ChromaDB
        Validate -->|original file| RawStore[(Raw PDF Store)]:::db
    end

    %% PHASE 2: RETRIEVAL & AGENTIC LOOP
    subgraph AgenticLoop["Phase 2: Agentic Query Graph (LangGraph)"]
        direction TB
        UserQ[User Asks Question]:::user --> Rewriter["LLM: Rewrite to standalone<br/>+ split into sub-questions"]:::llm
        Rewriter --> Orchestrator{"Needs Retrieval?<br/>(sees live corpus summary)"}:::llm

        Orchestrator -->|No - conversational| Generation
        Orchestrator -->|Yes| Search["Per sub-query: ChromaDB + BM25<br/>RRF fuse → 15 candidates"]:::db

        Search --> Stitch[Stitch whole parent sections]:::process
        Stitch --> Reranker["Cross-encoder (max over sub-queries)<br/>blended 50/50 with RRF → top 5"]:::process

        Reranker --> ContextAssembly["Assemble numbered context N<br/>+ inject raw tables / referenced assets"]:::process

        ContextAssembly --> Evaluator[LLM: Evaluator Node]:::llm

        Evaluator -->|Insufficient, retries left| Rewrite[LLM: Rewrite with different phrasing]:::llm
        Rewrite --> Search

        Evaluator -->|Insufficient, retries exhausted| Fallback[Decline to Answer]:::process
        Evaluator -->|Sufficient| TableReason{"Table in context?<br/>LLM → sandboxed arithmetic"}:::llm
        TableReason --> Generation["LLM: Streamed Answer<br/>with N citations"]:::llm
    end

    %% Connect the two halves
    ChromaDB -.->|Query / siblings| Search
    BM25 -.->|Query| Search
    SQLiteT -.->|Markdown, by ID| ContextAssembly
    SQLiteF -.->|Caption, by ID| ContextAssembly

    Generation --> Output["Answer + resolved citations<br/>(doc, page, bboxes)"]:::user
    Fallback --> Output
    Output -->|click citation| Viewer[PDF viewer at cited page]:::user
    RawStore -.-> Viewer
```

### The Agentic Loop Explained

1. **Rewriting, decomposition & routing.** The question is rewritten into a
   standalone form using the conversation history. A compound question
   ("compare X to Y") is split into one sub-question per line. A first-turn,
   non-compound question skips this LLM call. An orchestrator then makes one
   YES/NO decision, told what documents the library holds, and deliberately
   biased toward searching.
2. **Hybrid, multi-query retrieval.** Each sub-query runs dense (ChromaDB)
   and sparse (BM25) search. All result lists are fused with Reciprocal Rank
   Fusion into a 15-candidate pool. Chunks from the same heading section are
   stitched back into the whole section.
3. **Reranking.** A cross-encoder scores each candidate against every
   sub-query and keeps the best score. That score is blended 50/50 with the
   RRF score, so exact keyword matches on tables aren't ranked too low, and
   the top 5 are kept.
4. **Context assembly.** Each table's raw markdown is fetched from SQLite,
   because the embedded text is a number-free summary. Tables and figures
   referenced in the prose ("see Table 2") are injected too. Each excerpt is
   numbered `[N]`, and the model only ever cites those numbers.
5. **Evaluator.** A separate LLM judge decides whether the context answers
   *every* sub-question.
6. **The loop.** If not, the query is rewritten with different wording and
   searched again, up to `max_retries` (2) times. After that, the system
   declines to answer.
7. **Table reasoning.** If a table is in context and math is needed, the LLM
   extracts variables and an expression, which a restricted AST evaluator
   computes (no code execution).
8. **Generation & citations.** The answer streams token by token. `[N]`
   markers are resolved to document, page and bounding boxes. Clicking a
   citation opens the original PDF at that page.

> [!IMPORTANT]
> **Known gaps.**
> - The evaluator is one small-model judgement call, not a guarantee.
> - There is no separate citation-verification step.
> - Bounding boxes are stored and returned, but the PDF viewer doesn't
>   highlight them yet; it only jumps to the page.
> - The in-app `GraphDiagram.tsx` doesn't show the `table_reasoning` node
>   yet.
>
> See §11 of [docs/ARCHITECTURE.md](../docs/ARCHITECTURE.md) for the full list.
