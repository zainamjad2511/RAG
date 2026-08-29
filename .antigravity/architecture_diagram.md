# Complete Agentic RAG Architecture

Here is the complete, end-to-end flow of the application. It maps out everything from the moment a PDF is uploaded, all the way through the agentic retry loop to the final user answer.

> [!NOTE]
> This diagram describes what is **actually implemented**. Where a planned
> capability isn't built yet, it is called out rather than drawn - see the
> "What this does not do" note under the diagram, and Track 2 in
> [docs/demo-implementation-plan.md](../docs/demo-implementation-plan.md).

> [!NOTE]
> **Models Used** (defaults in `app/config.py`, overridden by `.env`):
> *   **Embedding Model:** `BAAI/bge-small-en-v1.5` (Fast, CPU-friendly embedding model)
> *   **Reranker Model:** `BAAI/bge-reranker-base` (Improves search accuracy)
> *   **Vision Model:** `gemini-3.5-flash-lite` (For figure captioning during ingestion).
>     Only the API key is validated at startup, never the model name - a bad
>     id fails at the first caption call, mid-ingestion.
> *   **Main LLM:** Configurable via `LLM_PROVIDER`. The current `.env` runs
>     `llama-3.1-8b-instruct-nvfp4` through the OpenAI-compatible provider
>     against a self-hosted `OPENAI_BASE_URL`, not real OpenAI. `qwen2.5:7b`
>     via Ollama is the other supported path.

```mermaid
flowchart TB
    classDef llm fill:#f9d0c4,stroke:#333,stroke-width:2px,color:black
    classDef db fill:#c4e1f9,stroke:#333,stroke-width:2px,color:black
    classDef process fill:#e1f9c4,stroke:#333,stroke-width:2px,color:black
    classDef user fill:#f9e1c4,stroke:#333,stroke-width:2px,color:black

    %% PHASE 1: INGESTION
    subgraph Ingestion["Phase 1: Ingestion Pipeline"]
        direction TB
        Upload[User Uploads PDF]:::user --> Docling[Docling Parser]:::process
        Docling -->|Tables| HasCap{Native caption in the PDF?}:::process
        Docling -->|Figures| HasCapF{Native caption in the PDF?}:::process
        Docling -->|Text Blocks| Chunker{"Headings present?<br/>HeadingAware : Fallback"}:::process

        HasCap -->|No| TableSum[LLM: Generate Table Summary]:::llm
        HasCap -->|Yes| SQLiteT
        HasCapF -->|No| FigCap[Vision: Generate Caption]:::llm
        HasCapF -->|Yes| SQLiteF

        TableSum -->|Save Raw Markdown| SQLiteT[(SQLite: Table Store)]:::db
        FigCap -->|Save Raw Image| SQLiteF[(SQLite: Figure Store)]:::db
        
        TableSum -->|Summaries| Chunker
        FigCap -->|Captions| Chunker
        
        Chunker -->|Splice summaries in<br/>place of placeholders| Embedder[Embedder: bge-small-en]:::process
        Embedder -->|Save Vectors| ChromaDB[(ChromaDB: Vector Store)]:::db
        Chunker -->|Save Keywords| BM25[(BM25: Keyword Store)]:::db
    end

    %% PHASE 2: RETRIEVAL & AGENTIC LOOP
    subgraph AgenticLoop["Phase 2: Retrieval & Agentic Loop"]
        direction TB
        UserQ[User Asks Question]:::user --> Rewriter[LLM: Rewrite to Standalone Query]:::llm
        Rewriter --> Orchestrator{Needs Retrieval?}:::llm

        Orchestrator -->|No - greeting/meta| Generation
        Orchestrator -->|Yes| VectorSearch[Search ChromaDB & BM25]:::db
        
        VectorSearch --> Reranker[Reranker: bge-reranker-base]:::process
        Reranker --> TopChunks[Top N Chunks Selected]:::process
        
        TopChunks --> MetadataCheck{Has Table/Figure Metadata?}:::process
        MetadataCheck -->|Yes| FetchDB[Fetch Raw Table Markdown / Figure Caption Text]:::db
        MetadataCheck -->|No| ContextAssembly[Assemble Numbered Prompt]:::process
        FetchDB --> ContextAssembly
        
        ContextAssembly --> Evaluator[LLM: Evaluator Node]:::llm
        
        Evaluator -->|Insufficient, retries left| Rewrite[LLM: Rewrite Search Query]:::llm
        Rewrite --> VectorSearch
        
        Evaluator -->|Insufficient, retries exhausted| Fallback[Decline to Answer]:::process
        Evaluator -->|Context Sufficient| Generation[LLM: Final Answer Generation]:::llm
    end

    %% Connect the two halves
    ChromaDB -.->|Query| VectorSearch
    BM25 -.->|Query| VectorSearch
    SQLiteT -.->|Markdown, by ID| FetchDB
    SQLiteF -.->|Caption text, by ID| FetchDB

    Generation --> Output[Answer + Resolved Citations]:::user
    Fallback --> Output
```

### The Agentic Loop Explained
Look at the bottom half of the diagram. The "Agentic Loop" is what reduces the
chance of the AI answering from something it didn't actually retrieve:

1. **Rewriting & Routing:** The question is first rewritten into a standalone
   form using the conversation history (so *"What about dental?"* becomes a
   question that stands on its own). An orchestrator LLM then makes a single
   binary call: does this need a document lookup at all, or is it a greeting or
   a meta question it can just answer?
2. **Hybrid Retrieval:** Dense (ChromaDB) and sparse (BM25) searches run in
   parallel and are fused by Reciprocal Rank Fusion into a deliberately wide
   15-candidate pool, then a cross-encoder reranker makes the precise cut to
   the top 5.
3. **Context Assembly:** It takes those chunks and explicitly fetches each
   table's raw markdown from SQLite, because the *embedded* text is only a
   lossy, number-free summary. Each excerpt is numbered `[N]`, and the model is
   asked to cite those numbers rather than write filenames or page numbers
   itself - the `[N]` is resolved back to a real source afterwards, so a
   citation can't point at a document that wasn't in the prompt.
4. **The Evaluator Node:** Before answering, a separate LLM prompt acts as a
   judge, reading the assembled context and asking: *"Is the answer to the
   user's question actually in here?"*
5. **The Loop:** If the Evaluator says "No", the query is rewritten with
   different phrasing and searched again - up to `max_retries` (2) times. If it
   still can't find enough, it declines to answer rather than guessing.

> [!IMPORTANT]
> **What this does not do.** The evaluator is one small-model judgement call,
> not a guarantee - it can pass context that doesn't really answer the
> question, and it has been observed attributing a correct number to the wrong
> excerpt. There is also **no query decomposition**: a compound question
> ("compare X to Y") is retrieved for as a single query, not split into
> separate searches. Multi-hop decomposition and a citation-verification step
> are both Track 2 items (§6.1, §6.4), not built.
