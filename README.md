# Agentic RAG

A self-hosted, multi-modal agentic RAG system. Upload PDFs; it parses their text, tables and
figures, indexes them for hybrid retrieval, and answers questions with an agent loop that
decides whether to search at all, judges whether what it found is sufficient, retries with a
different query when it isn't, and cites the pages it used. Every step is streamed to the UI
and recorded so you can replay exactly what happened.

Backend: FastAPI + LangGraph (Python 3.12). Frontend: Next.js 16 / React 19 / TypeScript.

---

## What it actually does

**Query path** — a compiled LangGraph state machine (`app/graph/build_graph.py`):

```
                    ┌──────────────────┐
        ┌──────────►│  query_rewriter  │  resolve pronouns/context into a standalone question
        │           └────────┬─────────┘  (on retry: rephrase the query that just failed)
        │                    │ first pass
        │           ┌────────▼─────────┐
        │           │   orchestrator   │  does this need the documents at all?
        │           └───┬──────────┬───┘
        │      needs docs          │ conversational
        │           ┌───▼──────┐   │
        │           │ retrieve │   │      dense (Chroma) + sparse (BM25), fused by RRF → 15 candidates
        │           └───┬──────┘   │
        │           ┌───▼──────┐   │
        │           │  rerank  │   │      BGE cross-encoder, blended 50/50 with RRF score → top 5
        │           └───┬──────┘   │
        │           ┌───▼──────┐   │
        │           │evaluator │   │      are these excerpts enough to answer?
        │           └─┬──────┬─┘   │
        │  not enough │      │ sufficient │
        │  ┌──────────▼──┐   │     │
        └──┤increment_retry│  │     │     bounded by MAX_RETRIES (default 2)
           └───────────────┘  │     │
              retries spent  ┌▼─────▼──┐
           ┌──────────┐      │generator│  streams tokens, emits [N] citations resolved to file+page
           │ fallback │◄─────┘         └──┘
           └──────────┘   "not enough information to answer confidently"
```

Two design choices worth calling out:

- **The routing decision is deliberately lopsided.** A wrong "yes, search" costs one discarded
  retrieval pass. A wrong "no, don't search" means the question never touches the documents and
  the model answers from pretrained knowledge with no citations — the worst output this system
  can produce. The prompt says so explicitly, and the code treats any non-`N` reply as "search"
  so a malformed response can't route to the dangerous branch.
- **The orchestrator is told what's in the library.** `app/graph/corpus.py` builds a live
  description from the vector store — titles plus an LLM-generated per-document summary written
  at ingestion time — so "what's the deal with the desks at Valve?" is recognized as answerable
  from an ingested handbook instead of as general knowledge.

**Ingestion path** (`app/ingestion/pipeline.py`), run in a FastAPI background task on upload:

1. Docling parses the PDF into narrative text, section headers, tables and figure images.
   `[TABLE:id]` / `[FIGURE:id]` placeholders mark where each asset sat in the prose.
2. Tables get an LLM summary (or their own caption); figures get a Gemini vision caption.
   The **raw table markdown is stored separately** and re-injected verbatim at generation
   time — the embedded summary is deliberately lossy, so numbers are quoted, not paraphrased.
3. A heading-aware chunker (with a flat fallback for documents that have no heading signal)
   splices each asset's text in place and forces a chunk boundary around it, so two adjacent
   tables can't dilute one embedding across two topics.
4. `reference_linker.py` resolves "Table 2" / "slide 9" mentions in prose to real asset ids —
   never inventing one — so a chunk that only *refers* to an asset still gets its content.
5. Chunks are embedded and upserted into Chroma and the BM25 index. If any step fails, all
   four stores are rolled back for that `doc_id`.

**Observability** — `_instrumented()` wraps every graph node with timing and output logging, and
`LoggingLLMProvider` wraps whatever LLM provider is active so every prompt/response pair is
persisted, correlated by `request_id` through a contextvar. The frontend's Requests view
interleaves both into one chronological timeline next to an SVG of the graph showing the path
that request actually took.

---

## Architecture

Every external dependency sits behind an interface in `app/providers/`, and `app/config.py` is
the only place implementations are chosen. Swapping the LLM from a local Ollama Qwen to OpenAI
(or any OpenAI-compatible server, e.g. self-hosted SGLang/vLLM) is one env var.

```
app/
├── main.py                    FastAPI app; warms heavy models at startup, single-threaded
├── config.py                  Settings (pydantic-settings) + every provider factory
├── api/
│   ├── chat.py                POST /chat — SSE: status / delta / done / error
│   ├── documents.py           POST /documents (upload), GET, DELETE
│   ├── sessions.py            conversation list / history / delete
│   └── requests.py            GET /requests, /requests/{id} — trace data
├── graph/
│   ├── build_graph.py         node registration, conditional routing, instrumentation
│   ├── state.py               GraphState TypedDict
│   ├── corpus.py              cached "what's in the library" summary
│   ├── context.py             shared excerpt building + table/figure injection
│   └── nodes/                 query_rewriter, orchestrator, retrieve, rerank,
│                              evaluator, generator, control (retry/fallback)
├── ingestion/
│   ├── pipeline.py            orchestrates parse → summarize → chunk → embed → store
│   ├── chunker.py             HeadingAwareChunker + FallbackChunker
│   ├── table_handler.py       sparse-grid table reconstruction (colspan/rowspan safe)
│   ├── table_summary.py  figure_caption.py  document_summary.py  context_builder.py
│   ├── reference_linker.py    "Table 2" → asset id
│   └── status.py              in-memory upload status ledger
└── providers/                 base.py + implementation for each seam
    ├── llm/                   qwen_ollama · openai_provider · logging_provider (wrapper)
    ├── embeddings/            bge_local (BAAI/bge-small-en-v1.5)
    ├── reranker/              bge_reranker (BAAI/bge-reranker-base)
    ├── vectorstore/           chroma_store          keyword/  bm25_store
    ├── documentparser/        docling_parser        vision/   gemini_provider
    └── tablestore/ figurestore/ logstore/           (all SQLite)

frontend/                      Next.js 16 App Router client
├── app/page.tsx               chat · empty · documents · requests views
├── hooks/                     useChatStream (SSE parser) · useSessions · useDocuments
├── components/                ChatView, Composer, DocumentsView, RequestsView,
│                              GraphDiagram, CitationChip, Sidebar, ...
└── lib/                       api.ts · types.ts
```

---

## Running it

Requires Python 3.12+, [uv](https://docs.astral.sh/uv/), Node 20+, and either a running Ollama
instance or an OpenAI-compatible endpoint.

```bash
# backend
uv sync
cp .env.example .env          # then fill in what you need (see below)
uv run uvicorn app.main:app --reload      # http://localhost:8000

# frontend (separate terminal)
cd frontend && npm install && npm run dev # http://localhost:3000
```

First backend start is slow: the Docling parser, the embedder and the reranker are all loaded
at startup on purpose (lazy loading raced across request threads and produced unrelated-looking
numpy import errors).

### Configuration

All settings live in `Settings` (`app/config.py`) and are read from `.env`:

| Variable | Default | Notes |
|---|---|---|
| `LLM_PROVIDER` | `qwen` | `qwen` (Ollama) or `openai` |
| `QWEN_BASE_URL` / `QWEN_MODEL` | `http://localhost:11434` / `qwen2.5:7b` | |
| `OPENAI_API_KEY` / `OPENAI_MODEL` | — / `gpt-4o-mini` | |
| `OPENAI_BASE_URL` | unset | set to point at any OpenAI-compatible server |
| `EMBEDDING_MODEL` | `BAAI/bge-small-en-v1.5` | runs locally |
| `RERANKER_MODEL` | `BAAI/bge-reranker-base` | runs locally |
| `CHROMA_PERSIST_PATH` / `CHROMA_COLLECTION` | `./data/chroma` / `documents` | collection name is a storage key — changing it orphans the corpus |
| `CHUNK_SIZE` / `CHUNK_OVERLAP` | `500` / `50` | words |
| `MAX_RETRIES` | `2` | agentic retry budget |
| `CORPUS_DESCRIPTION` | unset | one line telling the router what the corpus is about |
| `GEMINI_API_KEY` / `GEMINI_MODEL` | — / `gemini-3.5-flash-lite` | figure captioning only, at ingestion time |
| `MAX_DOCUMENT_SIZE_MB` | `200` | upload cap |
| `LOG_DB_PATH` | `./data/agentic_rag.db` | logs, tables, figures — one SQLite file |

Gemini is used for vision because the main LLM has no vision projector loaded; it is only
called during ingestion, never at query time.

### Scripts

```bash
bash scripts/check_llm.sh                             # LLM reachability check
PYTHONPATH=. uv run python scripts/ingest_demo.py     # ingest the demo PDFs in data/demo_docs
PYTHONPATH=. uv run python scripts/eval_orchestrator.py [runs]  # routing accuracy, live
PYTHONPATH=. uv run python scripts/reset_all.py       # wipe SQLite + Chroma + BM25 index
```

`eval_orchestrator.py` is a script rather than a unit test on purpose: routing accuracy is a
statistical property of a model + prompt pair, so only repeated live runs measure it. It
reports false-NO-RAG and false-RAG separately, because those errors cost very different amounts.

### Tests

```bash
uv run pytest
```

~180 tests across 18 files covering the chunkers, table handler, Docling parser, each graph
node, the stores, streaming, and the documents/sessions/chat APIs. They mock the LLM — no
running model is required.

---

## Known limitations

- **PDF only.** `get_document_parser()` raises `UnsupportedFormatError` for anything else, and
  OCR for scanned PDFs is explicitly disabled (`do_ocr=False`) — a scanned file fails fast with
  `NoTextLayerError` rather than burning minutes on an OCR pass nothing downstream handles.
- **No auth, no rate limiting**, and CORS is hardcoded to `http://localhost:3000`. This is a
  local-development system as it stands.
- **`retrieval_ms` is always 0.0.** It's stored, served from `/requests` and rendered in the
  trace UI, but `app/api/chat.py` never measures it — only total time is real.
- **Upload status is in-memory** (`app/ingestion/status.py`), so in-flight and failed upload
  state is lost on restart and would not survive more than one worker process.
- **`FigureRecord.transcript` is never populated.** `DoclingPdfParser` always sets it to `None`,
  so the transcript-aware captioning branch in `figure_caption.py` is currently unreachable —
  it exists for PPTX/HTML sources that carry real speaker notes or alt text.
- **`frontend/components/GraphDiagram.tsx` hardcodes a copy of the graph topology** from
  `build_graph.py`. Nothing tests the two against each other; a routing change needs a matching
  edit there.
- **BM25 index rebuilds in full on every upsert** and persists as a pickle. Fine at ~1–2k
  chunks; not beyond that.
- No CI, no Dockerfile, no deployment configuration.
- Cross-reference linking (`reference_linker.py`) only matches `Table N` / `Figure N` /
  `slide N`. "Note 13" and "Fig. 2-2" style numbering don't match, and many documents never
  number assets in prose at all.

## History

The first ingestion corpus was SEC EDGAR filings, parsed from HTML with BeautifulSoup
(`scripts/download_filings.py`, `app/ingestion/parser.py`). That whole path was removed in
`4d0d93b` when ingestion was rebuilt around Docling-parsed PDFs with real table and figure
extraction. An initial Next.js frontend (`de0bc1c`) was deleted in `13db7d0` and rebuilt from
scratch in `4056cfc`. See `agentic-rag-roadmap.md` for the V0–V8 plan this was built against
and `docs/multimodal-ingestion-architecture.md` for the ingestion seam design.
