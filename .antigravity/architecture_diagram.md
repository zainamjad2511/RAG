# Complete Agentic RAG Architecture

Here is the complete, end-to-end flow of the application. It maps out everything from the moment a PDF is uploaded, all the way through the agentic retry loop to the final user answer.

> [!NOTE]
> **Models Used:**
> *   **Embedding Model:** `BAAI/bge-small-en-v1.5` (Fast, CPU-friendly embedding model)
> *   **Reranker Model:** `BAAI/bge-reranker-base` (Improves search accuracy)
> *   **Vision Model:** `gemini-3.5-flash-lite` (For figure captioning during ingestion)
> *   **Main LLM:** Configurable (e.g., `qwen2.5:7b` via Ollama or `gpt-4o-mini`)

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
        Docling -->|Tables| TableSum[Generate Table Summaries]:::llm
        Docling -->|Figures| FigCap[Vision: Generate Captions]:::llm
        Docling -->|Text Blocks| Chunker[HeadingAwareChunker]:::process
        
        TableSum -->|Save Raw Markdown| SQLiteT[(SQLite: Table Store)]:::db
        FigCap -->|Save Raw Image| SQLiteF[(SQLite: Figure Store)]:::db
        
        TableSum -->|Summaries| Chunker
        FigCap -->|Captions| Chunker
        
        Chunker -->|Inject AI Summaries| Embedder[Embedder: bge-small-en]:::process
        Embedder -->|Save Vectors| ChromaDB[(ChromaDB: Vector Store)]:::db
        Chunker -->|Save Keywords| BM25[(BM25: Keyword Store)]:::db
    end

    %% PHASE 2: RETRIEVAL & AGENTIC LOOP
    subgraph AgenticLoop["Phase 2: Retrieval & Agentic Loop"]
        direction TB
        UserQ[User Asks Question]:::user --> QueryRouter{Query Router}:::process
        
        QueryRouter -->|Simple Query| VectorSearch[Search ChromaDB & BM25]:::db
        QueryRouter -->|Complex Query| Decomposer[LLM: Decompose Query]:::llm
        Decomposer --> VectorSearch
        
        VectorSearch --> Reranker[Reranker: bge-reranker-base]:::process
        Reranker --> TopChunks[Top N Chunks Selected]:::process
        
        TopChunks --> MetadataCheck{Has Table/Figure Metadata?}:::process
        MetadataCheck -->|Yes| FetchDB[Fetch Raw Markdown/Image from SQLite]:::db
        MetadataCheck -->|No| ContextAssembly[Assemble Final Prompt]:::process
        FetchDB --> ContextAssembly
        
        ContextAssembly --> Evaluator[LLM: Evaluator Node]:::llm
        
        Evaluator -->|Context Insufficient| Rewrite[LLM: Rewrite Search Query]:::llm
        Rewrite --> VectorSearch
        
        Evaluator -->|Context Sufficient| Generation[LLM: Final Answer Generation]:::llm
    end

    %% Connect the two halves
    ChromaDB -.->|Query| VectorSearch
    BM25 -.->|Query| VectorSearch
    SQLiteT -.->|Lookup by ID| FetchDB
    SQLiteF -.->|Lookup by ID| FetchDB

    Generation --> Output[Final Accurate Response]:::user
```

### The Agentic Loop Explained
Look at the bottom half of the diagram. The "Agentic Loop" is what prevents the AI from hallucinating:

1. **Routing & Decomposition:** If you ask a compound question (e.g., *"Compare Q1 revenue to Q2 revenue"*), the agent might split this into two separate searches.
2. **Context Assembly:** It grabs the top text chunks, and explicitly fetches the raw markdown tables from SQLite if the chunks contain a table ID.
3. **The Evaluator Node:** Before it tries to answer your question, a specialized LLM prompt acts as a judge. It reads the assembled context and asks: *"Is the answer to the user's question actually in here?"*
4. **The Loop:** If the Evaluator says "No", it triggers a retry loop! It rewrites your search query to be broader or more specific and searches ChromaDB again. It only proceeds to Generation when it is 100% confident it has the correct data!
