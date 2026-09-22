# Agentic RAG — System Architecture & Engineering Record

> **Status as of 2026-09-16** · commit `1a9f59a` · 84 commits · 260 tests passing
>
> This document describes what is **actually built and running**, traced from
> the source code, not from plans. Where something is planned but not built,
> or built but incomplete, it says so explicitly (see
> [§11 Known limitations](#11-known-limitations--honest-gaps)).

---

## Contents

1. [What the application is](#1-what-the-application-is)
2. [Engineering effort at a glance](#2-engineering-effort-at-a-glance)
3. [System overview](#3-system-overview)
4. [Technology stack & models](#4-technology-stack--models)
5. [Provider architecture (the "seams")](#5-provider-architecture-the-seams)
6. [Ingestion pipeline](#6-ingestion-pipeline)
7. [Query pipeline — the agentic graph](#7-query-pipeline--the-agentic-graph)
8. [Citations & PDF source navigation](#8-citations--pdf-source-navigation)
9. [API, streaming protocol & frontend](#9-api-streaming-protocol--frontend)
10. [Observability, storage & operations](#10-observability-storage--operations)
11. [Known limitations / honest gaps](#11-known-limitations--honest-gaps)
12. [Engineering log — problems found and fixed](#12-engineering-log--problems-found-and-fixed)
13. [Development timeline](#13-development-timeline)
14. [Repository map](#14-repository-map)

---

## 1. What the application is

A **self-hosted, multi-modal, agentic RAG system** (Retrieval-Augmented
Generation) over uploaded PDFs.

A user uploads a PDF. The system extracts its **text, section structure,
tables and figures**, uses LLM/vision models to make tables and figures
searchable, and indexes everything for **hybrid (dense + keyword) retrieval**.

When the user asks a question, the question doesn't go through a fixed
retrieve-then-generate pipe. It goes through a **LangGraph state machine**
that:

- rewrites the question into a standalone form, and splits compound questions
  into sub-questions (multi-hop),
- decides whether the documents are needed at all,
- searches, reranks, and stitches whole sections back together,
- has an LLM judge check whether the retrieved context is actually enough,
- **retries with a different query** if it isn't, and **declines to answer**
  if it still isn't after the retry limit,
- runs **sandboxed arithmetic** over table values when a question needs math,
- streams the answer token by token with **numbered citations**, each of which
  opens the source PDF at the cited page.

Every step, every LLM prompt/response and every timing is recorded and can be
replayed in a built-in **request inspector** UI.

---

## 2. Engineering effort at a glance

| Metric | Value |
|---|---|
| Development period | 2026-08-12 → 2026-09-16 (36 days, 18 active commit days) |
| Commits | 84 |
| Backend (Python, `app/`) | ~4,200 lines across ~60 modules |
| Frontend (TypeScript/React/CSS) | ~2,850 lines, 15 components, 3 hooks |
| Test suite (`tests/`) | ~3,000 lines, 24 test modules, **260 tests, all passing** |
| Design & planning docs | ~2,900 lines (`docs/`, `.antigravity/`) |
| Pluggable provider interfaces | 11 (LLM, embeddings, vector, keyword, reranker, vision, parser, table, figure, raw-doc, log) |
| LangGraph nodes | 9 |
| Supported LLM backends | Ollama (Qwen), any OpenAI-compatible server (incl. self-hosted SGLang/vLLM) |

The project went through several architectural generations (see
[§13](#13-development-timeline)): an HTML/SEC-filing v1, a linear RAG
endpoint, the LangGraph agentic loop, a Docling-based multi-modal ingestion
rebuild, a streaming-first API + Next.js frontend, and then retrieval,
reasoning and citation hardening.

A large share of the effort went into **finding and fixing real failure
modes seen on real documents**. Many of them are documented inline in the
code and summarised in [§12](#12-engineering-log--problems-found-and-fixed).

---

## 3. System overview

```mermaid
flowchart LR
    subgraph FE["Frontend — Next.js 16 / React 19"]
        UI[Chat · Documents · Requests views]
        PDF[PDF viewer modal]
    end

    subgraph API["FastAPI backend"]
        CHAT["/chat (SSE)"]
        DOCS["/documents"]
        SESS["/sessions"]
        REQ["/requests"]
    end

    subgraph CORE["Core"]
        GRAPH[LangGraph agentic graph]
        ING[Ingestion pipeline<br/>background task]
    end

    subgraph STORES["Persistence (local)"]
        CHROMA[(ChromaDB<br/>vectors + metadata)]
        BM25[(BM25 index<br/>pickle)]
        SQL[(SQLite<br/>tables · figures · messages ·<br/>request logs · node events ·<br/>LLM calls · ingestion warnings)]
        RAW[(Raw PDF store<br/>data/documents)]
    end

    subgraph MODELS["Models"]
        LLM[Main LLM<br/>OpenAI-compatible / Ollama]
        EMB[bge-small-en-v1.5]
        RR[bge-reranker-base]
        VIS[Gemini vision]
        DOCLING[Docling parser]
    end

    UI -->|POST query| CHAT --> GRAPH
    UI -->|upload / list / delete| DOCS --> ING
    UI --> SESS --> SQL
    UI --> REQ --> SQL
    PDF -->|GET file| DOCS --> RAW

    ING --> DOCLING
    ING --> LLM
    ING --> VIS
    ING --> EMB
    ING --> CHROMA & BM25 & SQL & RAW

    GRAPH --> LLM
    GRAPH --> EMB
    GRAPH --> RR
    GRAPH --> CHROMA & BM25 & SQL
```

---

## 4. Technology stack & models

**Backend:** Python 3.12, FastAPI, LangGraph, Pydantic Settings, ChromaDB,
`rank-bm25`, `sentence-transformers`, Docling, pypdfium2, `google-genai`,
`openai`, SQLite, managed with `uv`.

**Frontend:** Next.js 16, React 19, TypeScript, `react-markdown`. No UI
framework; the styling is custom CSS with a light/dark theme toggle.

**Models** (defaults in [app/config.py](../app/config.py), overridable via `.env`):

| Role | Model | Where it runs | Used at |
|---|---|---|---|
| Main LLM | `llama-3.1-8b-instruct-nvfp4` (current `.env`) via the OpenAI-compatible provider pointing at a self-hosted server; `qwen2.5:7b` via Ollama is the other supported path | Remote / self-hosted | Ingestion (table & document summaries) and every query |
| Embeddings | `BAAI/bge-small-en-v1.5` | Local, CPU | Ingestion + query |
| Reranker | `BAAI/bge-reranker-base` (cross-encoder) | Local, CPU | Query |
| Vision | `gemini-3.5-flash-lite` | Gemini API | Ingestion only (figure captions) |
| Document parsing | Docling (DocLayNet layout + TableFormer) | Local, CPU | Ingestion |

Vision is a separate provider because the self-hosted main LLM has no
multimodal projector: it returns a 500 on any image payload.

---

## 5. Provider architecture (the "seams")

Every external dependency sits behind an abstract base class in
`app/providers/*/base.py`. Exactly one place, [app/config.py](../app/config.py),
decides which concrete implementation to build. Every factory is wrapped in
`@lru_cache(maxsize=1)`, so heavy models load once per process.

| Interface | Implementation | Responsibility |
|---|---|---|
| `LLMProvider` | `OpenAIProvider`, `QwenOllamaProvider`, wrapped by `LoggingLLMProvider` | `complete()` and `stream()`, with optional `temperature` |
| `EmbeddingProvider` | `BGELocalEmbedder` | Text → vectors |
| `VectorStore` | `ChromaStore` | upsert, query, `get_by_metadata`, `list_documents`, `delete_by_doc` |
| `KeywordStore` | `BM25KeywordStore` | BM25 search, persisted to a pickle file |
| `Reranker` | `BGEReranker` | Cross-encoder scoring |
| `VisionProvider` | `GeminiProvider` | Image captioning with a timeout and retries |
| `DocumentParser` (Seam 1) | `DoclingPdfParser` | File → `ParsedDocument` |
| `Chunker` (Seam 5) | `HeadingAwareChunker`, `FallbackChunker` | Picked per document at runtime |
| `TableStore` | `SQLiteTableStore` | Verbatim table markdown, summary, page, bbox |
| `FigureStore` | `SQLiteFigureStore` | Image bytes, caption, page, bbox |
| `RawDocumentStore` | `LocalRawDocumentStore` | Original PDF for citation viewing (built so an S3/MinIO store can be added later) |
| `LogStore` | `SQLiteLogStore` | Conversations, request logs, node traces, LLM calls, ingestion warnings |

`LoggingLLMProvider` is a decorator. It records every prompt/response pair
and tags it with the current `request_id` and graph node, read from a
`ContextVar`. No node code has to know about logging.

The **`ParsedDocument` contract** is the boundary between parsing and
everything downstream. It is parser-agnostic, so a future DOCX/PPTX/HTML
parser only needs to produce the same structure:

```text
ParsedDocument
├── text          flattened narrative with [TABLE:id] / [FIGURE:id] placeholders
├── text_blocks   ordered TextBlock(text, page_no, is_heading, bbox)
├── tables        ParsedTable(id, markdown, row_labels, caption, page_no, bbox)
└── figures       ParsedFigure(id, image, mime_type, transcript, caption, page_no, bbox)
```

---

## 6. Ingestion pipeline

Entry point: `POST /documents` → background task →
[`ingest_document()`](../app/ingestion/pipeline.py).

```mermaid
flowchart TB
    classDef llm fill:#f9d0c4,stroke:#333,color:black
    classDef db fill:#c4e1f9,stroke:#333,color:black
    classDef proc fill:#e1f9c4,stroke:#333,color:black
    classDef user fill:#f9e1c4,stroke:#333,color:black

    U[PDF upload]:::user --> V{"Validate<br/>.pdf ext · %PDF- magic bytes ·<br/>≤200 MB · ≤100 pages ·<br/>≤3 concurrent ingestions"}:::proc
    V -->|reject| E[400 / 413 / 429]:::user
    V -->|accept, status=processing| BG[Background task]:::proc
    BG --> CLR[delete_by_doc on all stores<br/>idempotent re-ingest]:::proc
    CLR --> P[Docling parse<br/>OCR off · picture images on]:::proc
    P --> DS[LLM: 2–3 sentence<br/>document summary]:::llm

    P -->|tables| TC{Native caption?}:::proc
    TC -->|yes| TS[(SQLite: tables)]:::db
    TC -->|no| TSUM[LLM: one-sentence summary<br/>+ 100 words of preceding context]:::llm --> TS

    P -->|figures| FC{Native caption?}:::proc
    FC -->|yes| FS[(SQLite: figures)]:::db
    FC -->|no| FCAP[Gemini: detailed caption<br/>+ context · preamble stripped]:::llm --> FS

    P -->|text blocks| CH{"Any headings?"}:::proc
    CH -->|yes| HAC[HeadingAwareChunker]:::proc
    CH -->|no| FBC[FallbackChunker]:::proc
    TS -. summary + row labels .-> HAC & FBC
    FS -. caption .-> HAC & FBC

    HAC & FBC --> RL[Reference linker<br/>'Table 2' / 'Fig. 3-1' → asset ids]:::proc
    RL --> EMB[Embed bge-small]:::proc
    EMB --> CHR[(ChromaDB)]:::db
    RL --> BM[(BM25)]:::db
    BG --> RAWS[(Raw PDF store)]:::db
    BG -->|success| READY[status=ready ·<br/>corpus cache reset]:::user
    BG -->|failure| RB[Roll back all stores ·<br/>status=failed]:::user
```

### 6.1 Upload validation & concurrency ([app/api/documents.py](../app/api/documents.py))

- Extension check, then a **`%PDF-` magic-byte check**, so a renamed file is
  rejected.
- Filenames are reduced to their basename to block **path traversal**.
- The upload is streamed to disk in 1 MB pieces and aborted with **413** as
  soon as it passes `max_document_size_mb`.
- Page count is checked with pypdfium2 (**≤100 pages**) before any expensive
  work starts.
- **At most 3 concurrent ingestions.** The slot is reserved under a lock
  *before* the first `await`, released immediately on every rejection path,
  and released by the background task when it finishes. Busy requests get
  **429**.
- `doc_id` = `slug(filename)-uuid8`. The id is readable in logs and unique
  even when two uploads share a name.
- On failure, the pipeline calls `delete_by_doc` on **all four stores**, so a
  half-finished run leaves no orphaned table or figure rows.
- The temporary upload is always cleaned up. On success, the PDF is moved into
  the `RawDocumentStore` so citations can open it.

### 6.2 Parsing ([app/providers/documentparser/docling_parser.py](../app/providers/documentparser/docling_parser.py))

- Walks Docling's item tree in document order and dispatches on type.
  `SectionHeaderItem` is checked **before** `TextItem` because it is a
  subclass of `TextItem`.
- Tables and figures are replaced **in place** by `[TABLE:id]` / `[FIGURE:id]`
  placeholders, so the chunker knows exactly where each asset sat in the prose.
- **Provenance** (page number and bounding box) is captured for every text
  block, table and figure. Extraction is defensive: a Docling schema change
  can't crash the parse.
- **Native captions** are read through `caption_text(doc)`. The earlier
  implementation read `.text` off `RefItem`s, which silently returned `None`
  for every asset.
- **Footnotes** are resolved through Docling's own reference links and
  appended to the table markdown. This replaced a fragile asterisk heuristic.
- **OCR is disabled on purpose.** It was triggering minutes of RapidOCR on a
  blank cover page. Scanned PDFs fail fast with a typed `NoTextLayerError`.
- Typed errors: `DocumentTooLargeError`, `CorruptedDocumentError`,
  `NoTextLayerError`, `UnsupportedFormatError`.

### 6.3 Table handling ([app/ingestion/table_handler.py](../app/ingestion/table_handler.py))

- If Docling marks real column headers, its own markdown/dataframe export is
  used. Export failures are logged as ingestion warnings.
- Otherwise a custom cleaner runs:
  - builds a **sparse grid** where each span cell appears once instead of
    being duplicated,
  - infers the true column layout from the **most common row shape**, which
    handles stacked multi-level headers without guessing which row is "the"
    header,
  - drops empty rows and columns,
  - **ignores out-of-bounds cells** instead of failing the whole document.
- **Table-of-contents detection.** DocLayNet sometimes classifies ToC pages
  as tables. If more than 30% of cells contain dot leaders (`.....` or
  `. . . .`), the table is dropped.
- **Row labels** (first-column values) are extracted and added to the
  embedded text. A one-sentence summary can miss a specific line item, and
  the labels still let BM25 find the table by exact term.

### 6.4 Asset enrichment

| Asset | Has native caption | No caption |
|---|---|---|
| Table | Caption is used as the embed text | LLM writes a **one-sentence, number-free** summary for retrieval, using up to 100 words of preceding narrative as context. The exact numbers come back from SQLite at query time. |
| Figure | Caption is used | Gemini writes a **detailed caption that states every visible number**. Figures have no raw-text backstop, so the caption is the only information the text-only LLM will ever see. Conversational openers ("Based on the image provided…", measured on 80% of captions) are removed with narrow regexes. The call has a 45 s timeout and 3 attempts with exponential backoff. A 1 s pause between figures helps with the rate limit. |
| Document | — | LLM writes a **2–3 sentence topic summary** from the first 6,000 characters. The orchestrator uses it to judge coverage. |

If a summary or caption fails, the pipeline doesn't abort. It stores a
placeholder and records an `ingestion_warnings` row, which the Documents view
shows.

### 6.5 Chunking ([app/ingestion/chunker.py](../app/ingestion/chunker.py))

Default chunk size is 500 words with 50 words of overlap. The chunk size is
counted in words, which gives a conservative token estimate. The strategy is
chosen per document by `get_chunker()`.

**`HeadingAwareChunker`**, used when the document has headings:

- forces a boundary at every heading and **never carries overlap across a
  section boundary**,
- sets `parent_section_id` = heading text (used later for section stitching),
- records `page_no` (the page where the chunk starts) and the list of
  **bboxes** covered by the chunk.

**`FallbackChunker`**, used when there are no headings, is a sliding window
over the flat placeholder text.

Rules that apply to **both** chunkers:

- **One asset per chunk.** Two back-to-back tables in one window produced a
  mixed-topic embedding that dense search dropped (seen on a real document).
- **At most 100 words of preceding narrative before an asset**
  (`ASSET_CONTEXT_WORDS`). An asset placed after a long, unrelated paragraph
  had its embedding diluted and was missed by retrieval.
- **No overlap carried out of an asset chunk.** The carried text would be
  table-summary text in a chunk with no `table_id`, so the raw table would
  never be injected for it.
- Both chunkers go through one `_chunk_record()` builder, so every chunk has
  the same keys. A missing key once caused a `KeyError` that only showed up on
  documents without headings.

### 6.6 Reference linking ([app/ingestion/reference_linker.py](../app/ingestion/reference_linker.py))

Finds references in the prose such as "Table 2", "Fig. 3", "slide 9",
"Table 1.4" or "Fig 2-2", and maps them to real asset ids. It uses two
sources:

1. numbers parsed from the assets' own captions ("Figure 2-2: …"),
2. the order in which assets appear (1-based).

A reference that doesn't match a known asset is ignored. The linker **never
invents an id**. Matches are stored as `ref_table_id` / `ref_figure_id` on the
chunk, minus any assets already embedded in that chunk.

### 6.7 Indexing

Every chunk is embedded and upserted into **ChromaDB** and **BM25** with this
metadata:

```text
doc_id, source_filename, doc_title, doc_summary, chunk_index,
table_id, figure_id, ref_table_id, ref_figure_id,
parent_section_id, page_no, bboxes (JSON)
```

---

## 7. Query pipeline — the agentic graph

Defined in [app/graph/build_graph.py](../app/graph/build_graph.py). The
shared state is `GraphState`:

```text
session_id, request_id, query, rewritten_query, history,
needs_rag, retrieved_docs, docs_sufficient, retry_count,
final_response, citations, reasoning_output
```

```mermaid
flowchart TD
    S((User query)) --> QR[query_rewriter]
    QR -->|retry_count == 0| ORC{orchestrator}
    QR -->|retry_count > 0| RET
    ORC -->|needs docs| RET[retrieve<br/>per sub-query: Chroma top-10 + BM25 top-10<br/>RRF → 15 · section stitching]
    ORC -->|conversational| GEN
    RET --> RR[rerank<br/>cross-encoder max over sub-queries<br/>blended 50/50 with RRF → top 5]
    RR --> EV{evaluator}
    EV -->|sufficient| TR[table_reasoning<br/>only if a table is in context]
    EV -->|insufficient, retries left| INC[increment_retry]
    EV -->|insufficient, retries exhausted| FB[fallback]
    INC --> QR
    TR --> GEN[generator<br/>streams tokens · resolves N citations]
    GEN --> X((Answer + citations))
    FB --> X
```

Every node is wrapped by `_instrumented()`, which records start/end,
elapsed time and a JSON copy of the node's state update. It also sets the
`ContextVar` that `LoggingLLMProvider` reads.

### 7.1 `query_rewriter`

- **First pass, no history, question doesn't look compound** (no
  "and"/"vs"/"compare"/"difference"/"both", at most one `?`): returns the
  query unchanged **without calling the LLM**.
- **Otherwise:** the LLM rewrites the question into standalone form using the
  last 10 messages ("What about dental?" becomes a full question), and
  **splits compound questions into one sub-question per line**. This is the
  multi-hop decomposition.
- **On retry:** a separate prompt receives the original question and the
  query that failed, and is asked for *different* wording (broader, narrower,
  or alternate terms). Repeating the failed query would just depend on
  evaluator randomness.

### 7.2 `orchestrator`

A binary YES/NO routing call at `temperature=0`. The design is deliberately
lopsided:

- **Wrong YES** costs one discarded retrieval (about a second), and the
  evaluator catches it later.
- **Wrong NO** means the model answers from its own training data with no
  sources and nothing downstream can catch it. This was measured at 4 out of
  5 runs for "What is the deal with the desks at Valve?" on the earlier
  prompt.

To prevent this:

- The prompt asks two separate questions: *does the message request
  information at all?*, and only if so, *do the documents plausibly cover it?*
  It is told to lean toward YES only on the second question.
- It receives a **live corpus description** from
  [app/graph/corpus.py](../app/graph/corpus.py): every document's title,
  filename and ingestion-time summary, plus an optional operator-written
  `CORPUS_DESCRIPTION`. The description is cached for 5 minutes, reset after
  each ingestion, and never raises.
- In code, **any reply that doesn't start with "N" retrieves**. A blank or
  malformed reply can't route to the risky branch.
- [scripts/eval_orchestrator.py](../scripts/eval_orchestrator.py) measures
  routing accuracy over labelled cases across repeated runs, and reports
  false NO-RAG and false RAG separately.

### 7.3 `retrieve` (hybrid + multi-query + section stitching)

1. Splits `rewritten_query` into sub-queries, one per line.
2. For **each sub-query**, runs dense search (Chroma top-10) and sparse search
   (BM25 top-10).
3. Fuses **all** ranked lists with **Reciprocal Rank Fusion** (k = 60) into a
   wide pool of **15 candidates**. RRF uses rank rather than raw score, so
   Chroma distances and BM25 scores never need to be compared directly.
4. **Parent-section stitching.** For each candidate with a
   `parent_section_id`, it fetches *all* sibling chunks of that section,
   orders them by `chunk_index`, and returns the **whole section** as one
   chunk. Later chunks from a section already returned are skipped.

### 7.4 `rerank`

- Scores every candidate with the BGE cross-encoder **against each
  sub-query** and keeps each candidate's **best** score. A chunk that answers
  only one sub-question is therefore not penalised.
- **Blends the scores:** `0.5 × min-max(cross-encoder) + 0.5 × (RRF / max possible RRF)`.
  - The cross-encoder alone ranked a table with an exact keyword match too
    low. The general-purpose model isn't tuned for numeric tables.
  - RRF is divided by its **theoretical maximum** (2/k) instead of being
    min-max normalised. Min-max would score a set of uniformly weak matches as
    a confident 1.0.
- Keeps the **top 5**. An empty candidate list goes straight through, and the
  evaluator then rejects it, which triggers a retry and eventually the
  fallback.

### 7.5 Context assembly ([app/graph/context.py](../app/graph/context.py))

The evaluator, table reasoning and the generator all use this module, so
**they all see exactly the same context**. It was split out after a bug where
the evaluator judged context that didn't yet contain the injected tables.

For each chunk:

- `table_id` → the **raw table markdown** from SQLite is appended. The
  embedded summary deliberately contains no numbers.
- `ref_table_id` / `ref_figure_id` → the referenced table markdown or figure
  caption is appended ("Also referenced elsewhere in this excerpt…").
- Each piece gets a number `[N]`. A parallel `sources` list is built with
  `{index, source_filename, doc_title, page_no, doc_id, bboxes}`, where the
  bboxes are the chunk's own plus those of any referenced assets, with
  duplicates removed.
- Pieces are added in order until **2,000 words**, which protects small
  models with ~4k-token context windows.

### 7.6 `evaluator`

An LLM judge at `temperature=0` receives the original question, the rewritten
one and the numbered context, and answers YES or NO. The prompt requires that
**every sub-question** is answerable, and tells the model that a value it can
look up or calculate counts. For example, a "1–5 years of service" row answers
a question about 3 years.

The router then sends YES to `table_reasoning`, and NO to `increment_retry`
while `retry_count < MAX_RETRIES` (default 2), otherwise to `fallback`.

### 7.7 `table_reasoning` (sandboxed calculation)

- Runs only when the context contains a table.
- Asks the LLM (`temperature=0`) for JSON with `variables` and an
  `expression`, or `NONE` if no math is needed.
- Evaluates the expression with a **restricted AST evaluator**. It allows
  only numeric constants, the declared variable names, `+ - * / **` and unary
  `+`/`-`. Anything else raises an error.
  - An earlier version ran model-generated Python. That was a
    remote-code-execution hole, flagged as critical in
    [phase-c-d-fixes-plan.md](phase-c-d-fixes-plan.md) and replaced.
- The result (or the error) is passed to the generator as
  `reasoning_output`, so the model uses a computed number instead of doing
  the math itself.

### 7.8 `generator`

- **RAG branch:** streams tokens from the LLM. The prompt:
  - allows answering only from the excerpts,
  - requires citations as `[N]` only, never as a filename or page written by
    the model,
  - forbids narrating the reasoning process, and limits any calculation to
    one line,
  - lists sub-questions explicitly when the query was decomposed,
  - appends the `reasoning_output` when there is one.
- **Conversational branch:** one non-streamed completion. As a safety net, if
  the message turns out to be a real document question, the model is told to
  say it needs to look it up rather than answer from its own knowledge.
- Sends a `{"type":"start"}` event **before the first token**, so the UI
  shows "Writing the answer…" before the text appears rather than after.
- **Citation resolution:** the backend extracts `[N]` / `[1,3]` markers from
  the model's *own output* and matches them against `sources`. Numbers outside
  the valid range are dropped. Duplicates are removed by (filename, page).

### 7.9 `increment_retry` / `fallback`

Two small state nodes. `fallback` returns a fixed message: *"I don't have
enough relevant information in the documents to answer that confidently."*

---

## 8. Citations & PDF source navigation

End-to-end chain (built in phases 1–11 of
[pdf-citation-navigation-plan.md](pdf-citation-navigation-plan.md)):

```text
Docling prov (page, bbox)
  → TextBlock / ParsedTable / ParsedFigure
  → chunk metadata (page_no, bboxes JSON, doc_id)
  → build_context sources[N]
  → generator: [N] in answer → resolved citation
  → SSE `done` event + persisted in messages.citations_json
  → frontend CitationChip  "3 · Benefits Guide · p.12"
  → click → PdfViewerModal → GET /documents/{doc_id}/file → iframe at #page=12
```

- The model can't cite a document it wasn't shown, because it only ever
  writes numbers.
- **Citations are stored with the message**, so reopening an old conversation
  still shows working chips.
- The modal first checks with a GET (the route returns 405 on HEAD) and
  cancels the body as soon as the status is known. It shows a clear
  "source PDF isn't available" state for documents ingested before the raw
  store existed. Chips without a `doc_id` are shown as non-clickable
  "legacy" chips.
- The file endpoint either redirects to a presigned URL (the interface allows
  a cloud store) or streams the local file.
- **Bounding boxes are captured and stored all the way to the API response.**
  Highlighting the exact region in the viewer is **not built yet**
  ([§11](#11-known-limitations--honest-gaps)).

---

## 9. API, streaming protocol & frontend

### 9.1 REST API

| Method & path | Purpose |
|---|---|
| `POST /chat` | Runs the graph and streams **Server-Sent Events**. Queries are limited to 4,000 characters. |
| `POST /documents` | Upload and validate a PDF, start ingestion (returns `processing`) |
| `GET /documents` | Processing and failed uploads (from the in-memory ledger) plus ready documents (from Chroma) |
| `GET /documents/{id}/file` | Serve the original PDF |
| `GET /documents/{id}/warnings` | Ingestion warnings (failed captions/summaries, chunker choice, export errors) |
| `DELETE /documents/{id}` | Remove the document from vector, BM25, table, figure and raw stores and from the ledger |
| `GET /sessions` · `GET /sessions/{id}` · `DELETE /sessions/{id}` | Conversation list (titles taken from the first message), full history (up to 200 messages) including citations, delete |
| `GET /requests` · `GET /requests/{id}` | Request log, and a single request with its node events and LLM calls |
| `GET /health` | Liveness check |

On startup, the app loads the parser, embedder and reranker **in a single
thread**. Loading them lazily from concurrent threadpool requests caused
numpy import-lock races (`numpy._typing` ImportError / `numpy.dtypes`
RecursionError).

### 9.2 SSE protocol (`POST /chat`)

```text
event: status  data: {"stage": "retrieve", "label": "Searching documents..."}
event: delta   data: {"text": "Employees accrue "}
event: done    data: {"answer", "citations":[...], "session_id", "needs_rag"}
event: error   data: {"message": "..."}
```

LangGraph runs with `stream_mode=["custom","updates"]`:

- `updates` (a node finished) → `status` events,
- `custom` writer → `delta` tokens and the generator's start signal.

If the client disconnects, the stream stops and the turn is **not** saved.

### 9.3 Frontend ([frontend/](../frontend/))

| Area | What it does |
|---|---|
| `app/page.tsx` | Top-level shell with four views (empty, chat, documents, requests). Restores the last session from `localStorage`. |
| `hooks/useChatStream.ts` | Hand-written SSE parser on `fetch` + `ReadableStream`. Supports abort/stop and shows rotating placeholder text until the first real status arrives. After `done`, reloads the saved history from the server and clears the streaming copy (fixes duplicated and cross-session messages). |
| `hooks/useSessions.ts`, `useDocuments.ts` | Live data hooks: list, upload, delete, polling while documents are processing |
| `Sidebar` | Chat list grouped by date, new chat, links to Documents and Requests |
| `ChatView`, `MessageBubble`, `AssistantMessage`, `StatusLine`, `Composer` | Markdown answers, live status line, citation chips, stop button |
| `CitationChip`, `PdfViewerModal` | Clickable citations that open the source PDF at the cited page |
| `DocumentsView` | Upload, status (processing/ready/failed with error), delete, per-document ingestion warnings |
| `RequestsView`, `GraphDiagram` | **Request inspector**: per-request summary (RAG / conversational / fallback, retries, timings), graph diagram with the path taken highlighted, and a **single timeline of node events and the exact LLM prompts and responses** |
| `ThemeToggle`, `BrandGlyph`, `EmptyState` | Light/dark theme, branding, starter screen |

---

## 10. Observability, storage & operations

### 10.1 What is recorded

| Store | Contents |
|---|---|
| `logs/agentic_rag.jsonl` | Structured JSON logs from `agentic_rag.*` loggers, including extra fields and **full tracebacks** (the formatter originally dropped them) |
| `messages` | Conversation turns and their citations as JSON |
| `request_logs` | One row per chat request: rewritten query, used_rag, retry count, chunks, timings, approximate tokens, whether the fallback was hit |
| `node_events` | Per-node elapsed time and full state update, with millisecond timestamps |
| `llm_calls` | Every prompt, system prompt, response and latency, tagged with node and request |
| `ingestion_warnings` | Per-document quality signals |
| `tables` / `figures` | Verbatim table markdown and figure images with captions, pages and bboxes |

The tables above live in one SQLite file (`data/agentic_rag.db`). Chroma is
stored in `data/chroma/`, BM25 in `data/bm25_index.pkl`, and original PDFs in
`data/documents/<doc_id>/source.pdf`.

### 10.2 Configuration

Everything is set through `Settings` in [app/config.py](../app/config.py)
from `.env`: LLM provider/model/base URL, embedding and reranker models,
Chroma path and collection, chunk size and overlap, `MAX_RETRIES`,
`CORPUS_DESCRIPTION`, Gemini key and model, document size limit, and the
raw-document store provider and path.

### 10.3 Scripts

| Script | Purpose |
|---|---|
| `scripts/ingest_demo.py` | Ingests the demo corpus (Valve Employee Handbook, SSM Health Benefits Guide) from the command line |
| `scripts/eval_orchestrator.py` | Measures routing accuracy on labelled cases across repeated runs |
| `scripts/reset_all.py` | Clears SQLite, Chroma and BM25 |
| `scripts/check_llm.sh` | Checks that the LLM endpoint is reachable |

### 10.4 Test suite

260 tests in 24 modules (`pytest`, `asyncio_mode=auto`). They cover:

- the parser, with Docling fixtures,
- the table handler (spans, out-of-bounds cells, ToC detection),
- both chunkers (asset boundaries, overlap rules, page and bbox tracking),
- the reference linker, context assembly and corpus summary,
- the orchestrator's malformed-reply routing, and RRF and retrieval,
- rerank blending and multi-query behaviour,
- table-reasoning sandbox escapes,
- generator citation resolution and streaming, and LLM provider streaming,
- the chat SSE API, the documents API (magic bytes, path traversal, size,
  page and concurrency limits, rollback), and the sessions API,
- the table, figure, log and raw-document stores, and multi-hop downstream
  handling.

The tests use an isolated store, so they never touch the real vector store.

---

## 11. Known limitations / honest gaps

| Area | Gap |
|---|---|
| **Bbox highlighting** | Bboxes are captured, stored and returned in citations, but the frontend ignores them: `mapRawCitations` drops the field and the viewer only jumps to `#page=N`. Clicking a citation to highlight the exact passage is the next planned feature. |
| **In-app graph diagram** | `frontend/components/GraphDiagram.tsx` still shows the graph as it was before `table_reasoning`, so evaluator → generator is drawn directly. The request inspector's path highlighting doesn't show that node. |
| **Formats** | PDF only. There is no OCR, so scanned PDFs are rejected with `NoTextLayerError`. `ParsedFigure.transcript` is never populated. |
| **Evaluator** | One judgement call by a small model, not a guarantee. It has been seen accepting context that doesn't really answer the question, and attributing a correct number to the wrong excerpt. There is no separate citation-verification step. |
| **Table reasoning** | Uses the original query rather than the rewritten one. JSON parsing is fragile (fenced-block stripping only). The code uses `ast.Num`, which is deprecated and removed in Python 3.14. |
| **Reference linking** | Only numbered references ("Table 2") match. Schemes like "Note 13" don't. |
| **Status ledger** | Kept in memory, so processing and failed states are lost on restart (ready documents come back from Chroma). |
| **Metrics** | `retrieval_ms` is always 0. Token counts are word-count estimates, not tokenizer counts. |
| **Scale** | BM25 rebuilds the whole index on every upsert. `list_documents` scans all chunk metadata. Everything is local and single-process. |
| **Multi-tenancy & auth** | None. CORS only allows `localhost:3000`. |

---

## 12. Engineering log — problems found and fixed

These failures were each observed on real documents or real runs, and each
fix is recorded in a code comment next to the change:

1. **Orchestrator skipped retrieval for questions the documents covered**
   (4/5 runs), producing made-up answers with no sources. Fixed with an
   asymmetric prompt, the live corpus description, per-document summaries,
   "anything but N retrieves" in code, `temperature=0`, and an evaluation
   script.
2. **Routing flipped between runs** on borderline messages ("let's test it").
   Fixed with `temperature=0` on the routing and judging calls.
3. **Evaluator judged incomplete context.** Only the generator was injecting
   tables. Fixed by moving context assembly into a single shared module.
4. **Embeddings diluted by two tables in one chunk** caused a missed
   retrieval. Fixed with the one-asset-per-chunk rule.
5. **Embeddings diluted by long preceding paragraphs.** Fixed with the
   100-word context cap.
6. **Table summaries leaked into chunks without table metadata** through
   overlap, so raw tables were never injected. Fixed by not carrying overlap
   out of asset chunks.
7. **Cross-encoder ranked exact-match tables too low.** Fixed by blending
   with RRF.
8. **Min-max normalising RRF** made weak candidate sets look confident.
   Fixed by dividing by the theoretical maximum.
9. **Retries repeated the failed query.** Fixed with a dedicated retry
   rewrite prompt.
10. **Native captions were never read** (`RefItem.text` → `None` for all 97
    demo assets), so every asset paid for an unnecessary LLM or vision call.
    Fixed by using `caption_text(doc)`.
11. **80% of vision captions started with filler**, which made embeddings
    more alike. Fixed with prompt changes and conservative preamble removal.
12. **A Gemini call hung for about two hours** with no error. Fixed with a
    45 s timeout plus retries and backoff.
13. **Table-of-contents pages parsed as tables** in two independent PDFs,
    with two different dot-leader styles. Fixed with a dot-leader ratio
    filter.
14. **Out-of-bounds Docling cells** crashed whole documents. The cell is now
    dropped.
15. **OCR ran on a blank cover page** and added minutes. OCR is disabled and
    scanned PDFs fail fast.
16. **Missing chunk keys in `FallbackChunker`** (a `KeyError` that only
    appeared on documents without headings). Fixed with a single chunk-record
    builder.
17. **Remote code execution** in the first table-reasoning version. Replaced
    with a restricted AST evaluator.
18. **Upload concurrency race:** the check and the increment were separated
    by `await`s. Fixed by reserving under a lock before any `await`, and
    releasing on every rejection path.
19. **Concurrency counter went negative** because tests called the task
    directly. Fixed by moving slot release into a separate wrapper.
20. **Failed ingestions left orphaned rows.** Fixed by rolling back all
    stores. Raw uploads also piled up on disk, fixed with guaranteed cleanup.
21. **Path traversal and renamed non-PDF uploads.** Fixed with basename
    sanitisation and the magic-byte check.
22. **numpy import-lock race** on concurrent first requests. Fixed by loading
    models on one thread at startup.
23. **The JSON log formatter dropped tracebacks**, which left a real
    production failure impossible to diagnose. Fixed.
24. **The generator's status label arrived after the answer** had finished
    streaming. Fixed with an explicit start signal.
25. **UI messages were duplicated or leaked between sessions** after
    streaming. Fixed by resetting the stream after the history reload and on
    navigation.
26. **Citations disappeared after a page reload.** Fixed by storing them with
    the message.
27. **The PDF iframe rendered a 404 JSON body.** Fixed with a GET check first
    (HEAD returns 405 on this route).

---

## 13. Development timeline

| Stage | Highlights (from git history) |
|---|---|
| **v1: foundations** (mid-Aug) | HTML parsing, text chunking, Chroma ingestion for SEC filings, `/chat` with a linear RAG pipeline, cached provider factories, observability logging, SQLite log store |
| **v2: agentic graph** | `GraphState`, query rewriter, orchestrator, RRF + retrieve, cross-encoder rerank, evaluator, generator, conditional routing, `/chat` moved to LangGraph, per-node structured logging, retry rewrite |
| **v3/v4: multi-modal** | Docling tables → `TableStore` with verbatim injection, table-aware ingestion, Gemini vision, figure pipeline and `FigureStore`, reference linker |
| **Ingestion rebuild** | `DocumentParser` interface and Docling PDF parser, ToC filtering, heading-aware chunking with parent sections, page tracking, `Chunker` base with two strategies, narrative context for summaries and captions, citations through `[N]`, test suite |
| **Streaming-first app** | Routing diagnostics, SSE streaming across providers, the generator and the API, upload pipeline, session API, dynamic titles, Next.js frontend (shell, live data hooks, streaming chat, session persistence) |
| **Observability UI** | Request tracing API, request inspector with graph diagram and chronological timeline, deterministic LLM calls |
| **Hardening** | Document deletion, per-document summaries, upload security (magic bytes, path traversal, query length), concurrency limits, fault-tolerant table summaries, table structure export, ingestion warning storage |
| **Retrieval & reasoning** | Compound reference numbers, footnote resolution, metadata-based section stitching, **multi-hop decomposition with multi-query RRF**, **sandboxed table reasoning**, visible ingestion warnings, native Docling footnote references, conditional decomposition bypass, rotating status placeholders |
| **Source navigation** (to 2026-09-16) | Local raw document store, `doc_id` carried through citations, PDF viewer modal, clickable citations with legacy fallback, availability checks, stored citations, **bounding-box capture across blocks, chunks, stores and citations** |

---

## 14. Repository map

```text
app/
├── main.py                     FastAPI app, startup model loading, CORS, routers
├── config.py                   Settings + all provider factories (single place implementations are chosen)
├── logging_config.py           JSONL + console logging
├── api/                        chat (SSE) · documents · sessions · requests
├── graph/
│   ├── build_graph.py          graph wiring, routers, node instrumentation
│   ├── state.py                GraphState
│   ├── context.py              shared context assembly + citation sources
│   ├── corpus.py               live library description for the orchestrator
│   ├── node_context.py         ContextVar for LLM-call tagging
│   └── nodes/                  query_rewriter · orchestrator · retrieve · rerank ·
│                               evaluator · table_reasoning · generator · control
├── ingestion/
│   ├── pipeline.py             ingest_document() driver
│   ├── chunker.py, chunker_base.py
│   ├── table_handler.py        table cleaning / markdown / row labels / ToC filter
│   ├── table_summary.py, figure_caption.py, document_summary.py
│   ├── context_builder.py      preceding-narrative context for assets
│   ├── reference_linker.py     "Table N" → asset id
│   └── status.py               in-memory upload status ledger
└── providers/                  llm · embeddings · vectorstore · keyword · reranker · vision ·
                                documentparser · tablestore · figurestore · rawdocstore · logstore
frontend/                       Next.js app (app/, components/, hooks/, lib/)
tests/                          24 pytest modules, 260 tests
scripts/                        ingest_demo · eval_orchestrator · reset_all · check_llm
docs/                           this file + design plans (multimodal ingestion, demo plan,
                                citation navigation, phase C/D fixes, frontend checklist)
data/                           chroma/ · bm25_index.pkl · agentic_rag.db · documents/ · demo_docs/
```

**Running locally**

```bash
uv sync                                   # backend deps
uv run uvicorn app.main:app --reload      # API on :8000
cd frontend && npm install && npm run dev # UI on :3000
uv run pytest                             # 260 tests
```
