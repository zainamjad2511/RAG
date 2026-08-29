# Production Agentic RAG — Build Roadmap

**Owner:** Zain
**Start:** Aug 11, 2026 · **Semester starts:** Sep 6, 2026
**Goal:** A production-grade, multi-modal, agentic RAG system — modular enough to later become the core engine of a client-facing SaaS product.

---

## 1. High-Level Plan

| Version | Focus | Target window |
|---|---|---|
| V0 | Scaffolding & provider abstraction | Aug 11–13 |
| V1 | Text-only vertical slice (plain RAG, no agent loop) | Aug 13–17 |
| V2 | Agentic loop (rewriter, orchestrator, evaluator, retry) | Aug 18–22 |
| V3 | Table ingestion — no hallucinated numbers | Aug 23–28 |
| V4 | Figure/image ingestion + text↔figure/table linking | Aug 29–Sep 4 |
| V5 | Evaluation harness + observability | Sep 5–onward (rolling, alongside semester) |
| V6 | Scale & production hardening | Ongoing through semester |
| V7 | GraphRAG exploration (optional/if needed) | After V6, if the use case justifies it |
| V8 | SaaS-ification (multi-tenant, user-uploaded sources, per-client LLM) | Post–portfolio-ready, future work |

**Rule for every version:** it must run end-to-end and produce a visible result before moving to the next. Don't let V2's agent loop block V1's basic pipeline from working — ship the boring version first, always.

---

## 2. Core Architecture Principles

1. **Provider abstraction everywhere.** Every external dependency (LLM, embedder, vector store, reranker) sits behind an interface. Nodes/business logic never import a vendor SDK directly — they call the interface. This is what makes Qwen ↔ OpenAI swaps, and later per-client LLM choice, a config change instead of a rewrite. **This includes the ingestion/parsing layer, not just query-time providers** — see the expanded note under V4 ("Ingestion as swappable components") for the full breakdown. Identified as a gap post-V4-build: the query-time providers (LLM/embedding/vectorstore/reranker) all got this treatment from V0; ingestion parsing didn't, and needs it just as much for the system to genuinely generalize across data sources/institutions later.
2. **Config-driven, not hardcoded.** Model names, chunk sizes, retry limits, thresholds all live in a config file/object, not scattered in code.
3. **Every version ships a working demo.** No version is "done" until you can run it end-to-end and see output.
4. **Every version gets committed + a short README note.** This is your portfolio paper trail — don't build it all in one branch and squash the history.
5. **Observability from V1, not bolted on later.** Even a simple `print`/log of latency and token counts in V1 sets the habit; Langfuse formalizes it in V5.

---

## 3. Repo Structure (target shape by V2)

```
agentic-rag/
├── app/
│   ├── main.py                  # FastAPI entrypoint
│   ├── api/
│   │   └── chat.py              # /chat endpoint (streaming)
│   ├── graph/
│   │   ├── state.py             # LangGraph state schema
│   │   ├── nodes.py             # rewriter, orchestrator, evaluator, generator nodes
│   │   └── build_graph.py       # graph wiring (edges, conditional routing)
│   ├── providers/
│   │   ├── llm/
│   │   │   ├── base.py          # LLMProvider interface
│   │   │   ├── qwen_ollama.py
│   │   │   └── openai_provider.py
│   │   ├── embeddings/
│   │   │   ├── base.py
│   │   │   └── bge_local.py
│   │   ├── vectorstore/
│   │   │   ├── base.py
│   │   │   └── chroma_store.py
│   │   └── reranker/
│   │       ├── base.py
│   │       └── bge_reranker.py
│   ├── ingestion/
│   │   ├── parser.py            # Docling wrapper (text, tables, figures)
│   │   ├── chunker.py
│   │   ├── table_handler.py     # table summary + raw structure storage
│   │   └── figure_handler.py    # vision captioning
│   ├── eval/
│   │   ├── ragas_runner.py
│   │   └── golden_set.json      # your hand-labeled Q/A pairs
│   └── config.py
├── data/
│   └── raw_docs/                # your ingestion source
├── frontend/                    # Next.js chat UI
├── tests/
├── docker-compose.yml           # Chroma, Langfuse, (optional) Ollama
├── .env.example
└── README.md
```

---

## 4. Version-by-Version Plan

### V0 — Scaffolding & Provider Abstraction (Aug 11–13)

**Goal:** Nothing "AI" works yet, but every seam is in place.

- [ ] Set up Python project (`uv` or `poetry`), FastAPI skeleton, `/health` endpoint
- [ ] Define `LLMProvider`, `EmbeddingProvider`, `VectorStore`, `Reranker` abstract base classes
- [ ] Implement `QwenOllamaProvider` (point at friend's server) and `OpenAIProvider` — both satisfying `LLMProvider`
- [ ] Implement `BGELocalEmbedder` (sentence-transformers, `bge-small-en-v1.5`)
- [ ] Implement `ChromaStore` (local, Docker or in-process)
- [ ] `config.py` — central place to select active providers per environment
- [ ] Docker Compose for Chroma (+ Ollama pointer via `.env` if not already running on friend's machine)
- [ ] Smoke test: embed a sentence, store it, query it back, get a Qwen completion — all through the interfaces

**Definition of done:** a script that ingests one hardcoded sentence, embeds it, stores it, retrieves it, and gets an LLM to answer a question about it — using only the provider interfaces, zero hardcoded vendor calls in business logic.

---

### V1 — Text-Only Vertical Slice (Aug 13–17)

**Goal:** Plain RAG, no agentic behavior yet. Prove the boring core works before adding intelligence.

- [ ] Pick your real data source (docs set — confirm which one before starting)
- [ ] `ingestion/parser.py`: load raw text docs (skip tables/figures for now — plain text extraction only)
- [ ] `ingestion/chunker.py`: simple recursive/semantic chunking, config-driven chunk size + overlap
- [ ] Ingest pipeline: parse → chunk → embed → upsert into Chroma (with source metadata per chunk: doc id, page, section)
- [ ] Retrieval: given a query, embed it, top-k similarity search
- [ ] Basic generation: stuff retrieved chunks into a prompt, call LLM, return answer
- [ ] Wire this into a single FastAPI `/chat` endpoint (non-streaming is fine for now)
- [ ] Minimal Next.js chat UI: input box, response display, nothing fancy
- [ ] Log latency + token counts per request (plain logging, pre-Langfuse)

**Definition of done:** you can ask a real question about your real docs through the UI and get a grounded (not hallucinated) answer, end to end.

**Explicitly out of scope for V1:** query rewriting, orchestrator, relevance evaluation, retries, reranking, tables, figures.

---

### V2 — Agentic Loop (Aug 18–22)

**Goal:** Implement your senior's flowchart in full, text-only.

- [ ] Define `GraphState` (query, rewritten_query, history, retrieved_docs, retry_count, final_response)
- [ ] Node: **Query Rewriter** (LLM 1) — rewrite using conversation history
- [ ] Node: **Orchestrator** (LLM 2) — binary decision: does this need retrieval?
- [ ] Node: **Retrieve** — hybrid retrieval: dense vector search (existing V1 logic) + sparse BM25 keyword search, run in parallel as two ranked lists
- [ ] Fuse the two ranked lists with **RRF** (Reciprocal Rank Fusion) — explicit ask from senior, not optional; BM25 catches exact-term/numeric matches (dollar figures, policy names, section names) that dense embeddings can blur
- [ ] Node: **Rerank** — plug in `bge-reranker-base` as a cross-encoder pass on the RRF-fused list for final ordering
- [ ] Node: **Document Relevance Evaluator** (LLM 3) — are retrieved docs sufficient for original + rewritten query?
- [ ] Conditional edge: if insufficient and retries available → increment retry, re-rewrite query, loop back to retrieve
- [ ] Conditional edge: if insufficient and retries exhausted → safe fallback response ("not enough relevant information found")
- [ ] Conditional edge: if orchestrator says "no RAG needed" → skip straight to main LLM call (conversational, no retrieval)
- [ ] Node: **Main Generator** — grounded response using original query + rewritten query + retrieved docs + history
- [ ] Save query + response to conversation memory (simple in-memory or SQLite for now)
- [ ] Wire full LangGraph graph with all conditional routing matching the flowchart exactly
- [ ] Update `/chat` endpoint to run the graph instead of the V1 linear pipeline

**Definition of done:** the exact flowchart your senior drew is running, observable via logs (which path did it take: RAG/no-RAG, retried or not, fallback or not).

---

### V3 — Table Ingestion (Aug 23–28)

**Goal:** Solve your senior's #1 concern — no hallucinated tabular values.

- [ ] Swap plain text parsing for **Docling** — extract text + tables as structured objects, not flattened text
- [ ] `table_handler.py`: for each table, generate (a) a natural-language summary for embedding/retrieval, (b) preserve the raw structured table (rows/columns) separately, keyed by a table ID
- [ ] Store both: summary embedded in vector store, raw table stored in a lookup (SQLite/JSON keyed by table ID) linked from the chunk metadata
- [ ] Update the **Main Generator** node: when a retrieved chunk references a table, fetch the raw table data and inject it verbatim into the prompt — never let the LLM paraphrase numbers from memory
- [ ] For numeric questions specifically, consider function-calling: give the LLM a tool to query the raw table structure directly rather than reading numbers out of prose
- [ ] Build a small hand-labeled test set: 10-15 Q/A pairs specifically about numbers in your tables, with known-correct answers — this becomes your first eval fixture (used properly in V5)
- [ ] Manually verify: ask 10 table-related questions, confirm zero hallucinated numbers

**Definition of done:** every number the system states in a table-related answer matches the source table exactly, verified against your hand-labeled set.

---

### V4 — Figure Ingestion + Text↔Reference Linking (Aug 29–Sep 4)

**Goal:** Solve the "text references Figure 3, system should connect them" problem.

- [ ] `figure_handler.py`: extract images via Docling, generate detailed captions using a vision-capable LLM (Qwen-VL if your friend's setup supports it, or a vision call via your OpenAI credit sparingly)
- [ ] Embed captions for retrieval; store the image reference (path/ID) alongside
- [ ] During chunking, detect explicit references ("as shown in Figure 3", "see Table 2") and attach the referenced table/figure ID directly to that chunk's metadata — so retrieval of the chunk automatically co-retrieves the referenced asset
- [ ] Update Main Generator: when a chunk with a linked figure/table is retrieved, always pull in the linked asset regardless of whether it independently ranked high in similarity search
- [ ] UI: render referenced images/tables alongside the text answer, not just prose

**Definition of done:** ask a question whose answer requires connecting body text to a specific referenced figure/table, and the system pulls both correctly — even if the figure alone wouldn't have ranked in top-k.

**Note:** this is genuinely the hardest version. Don't be surprised if it takes longer than the estimate — budget slack from V6/V7 timeline if needed once semester starts.

### Ingestion as swappable components (architecture gap identified post-V4 build)

Unlike the LLM/embedding/vectorstore/reranker layers, ingestion parsing was never put behind formal interfaces - it was built as one linear script (`docling_parser.py` → `table_handler.py` → `figure_caption.py` → `reference_linker.py` → `chunker.py`) with each step called directly by name, not assembled from swappable pieces. The good news: the *data contracts* passed between these steps (`ParsedDocument`/`ParsedTable`/`ParsedFigure`) are already format-agnostic, so this is a wiring/decomposition gap, not a rewrite. The full picture is **five separate seams**, not one - each is its own decision point that varies independently by data source/institution, and several of the current concrete implementations were empirically tuned against one HTML source's specific messiness rather than derived generically, so plugging in a new source doesn't make them automatically correct there, just possible to swap out:

1. **Source format parsing** - `DocumentParser` ABC. `HTMLDoclingParser` is the only implementation today. PDF, DOCX, and **audio** (a genuinely new modality, not yet anywhere in this roadmap - needs a transcription/speech-to-text step producing a text stream before anything else in the pipeline can run) would each be their own implementation.
2. **Table formatting/cleaning** - `TableFormatter` ABC. Today's mode-based row-shape-grouping heuristic (`table_handler.py`) is one strategy, tuned for HTML's missing header tags. A TableFormer-based strategy (for PDF), an LLM-based reformatting strategy (general-purpose fallback), or a no-op passthrough (for already-clean source data) would each be separate implementations - independent of which `DocumentParser` extracted the raw table.
3. **Figure captioning strategy** - sits on top of `VisionProvider` (already an interface - *which* vision model to call). The strategy *around* it (transcript-detection heuristic, two-tier prompt logic in `figure_caption.py`) is currently hardcoded inline and needs its own interface, since a different source's figures may have no adjacent transcript, a different signal to lean on (alt-text, a real `<figcaption>`), or nothing at all.
4. **Reference-linking strategy** - `reference_linker.py`'s regex ("Table N"/"Figure N"/"slide N") is one numbering convention. Another institution's documents might use "Exhibit A", "Appendix 3", footnote-only markers, or no numbering at all - this pattern-matching needs to be swappable/configurable per source, not one shared hardcoded regex.
5. **Chunking/boundary strategy** - `chunk_text_with_assets`'s word-count-window-with-forced-asset-boundary approach is one strategy, built reactively because that HTML source carried no heading signal Docling could detect. A well-structured PDF might genuinely warrant Docling's own `HybridChunker` instead - this should be a swappable choice per source, not the one approach everything uses.

- [ ] Extract each of the five seams above into its own ABC + factory (mirroring how `LLMProvider`/`get_llm_provider()` works), starting with `DocumentParser` (`HTMLDoclingParser` as the first implementation) since it's the one most other pieces depend on
- [ ] Add new implementations behind each interface only when an actual new source/institution needs one (PDF parser, audio parser, a second `TableFormatter`, ...) rather than speculatively building variants with nothing to validate them against
- [ ] Per-source/per-client config picks a combination of implementations across all five seams (which parser, which table formatter, which reference-linking convention, ...) - so a new institution is "assemble the right components" rather than "fork and edit the pipeline" (this is also where V8's per-client config lands, once multi-tenancy is real)

---

### V5 — Evaluation Harness + Observability (Sep 5 onward, rolling)

**Goal:** Turn "it seems to work" into measured, defensible claims.

- [ ] Stand up **Langfuse** (self-hosted, Docker) — trace every graph run: which nodes fired, latency per node, token counts, cost estimate
- [ ] Expand your hand-labeled golden set (from V3) to 30-50 Q/A pairs covering text, tables, and figures
- [ ] Wire up **RAGAS**: faithfulness, context precision, context recall, answer relevance — point the judge LLM at Qwen to keep it free
- [ ] Custom eval: tabular numeric accuracy (exact match against golden set), since general RAGAS metrics won't catch this specifically
- [ ] Run the eval suite, record baseline numbers in the README
- [ ] This is also where you A/B your provider choices — compare Qwen-7B vs Qwen-14B vs OpenAI on the same eval set, log cost/latency/quality tradeoffs. This comparison table becomes a genuinely strong writeup artifact.

**Definition of done:** a `make eval` (or equivalent) command that runs your golden set through the pipeline and outputs faithfulness/precision/recall/cost numbers you can quote.

---

### V6 — Scale & Production Hardening (ongoing through semester)

**Goal:** Prove it survives more than a toy dataset.

- [ ] Ingest a moderate-sized corpus (your senior's ask) — not 5 documents, more like hundreds of pages / dozens of documents with real structural variety
- [ ] Add caching (embedding cache so re-ingestion doesn't recompute unchanged docs; response cache for repeated queries if relevant)
- [ ] Add basic rate limiting / concurrency handling on the FastAPI layer
- [ ] Batch ingestion pipeline (so adding new docs doesn't require re-running everything)
- [ ] Error handling: what happens when the LLM call fails, times out, or returns malformed output — retries with backoff, graceful degradation
- [ ] Cost tracking dashboard (Langfuse gives you this largely for free once V5 is in place)

**Definition of done:** the system handles a realistic document volume without falling over, and you can articulate what would need to change to 10x the scale further.

---

### V7 — GraphRAG Exploration (optional, only if the use case justifies it)

**Goal:** Your senior flagged this as "if necessary" — don't force it.

- [ ] Only pursue this if your chosen use case has genuinely important entity/relationship structure (cross-references between people/orgs/clauses, not just tables/figures — those are already solved in V3/V4)
- [ ] If pursuing: build a small knowledge graph layer (Neo4j free tier, or a lightweight NetworkX-based graph if you want to avoid another service) alongside the vector store
- [ ] Compare retrieval quality: vector-only vs vector+graph on a subset of your eval set with genuinely relational questions
- [ ] Document the tradeoff honestly — GraphRAG adds real complexity and cost; your writeup should explain *when* it's worth it, not just that you used it

**Definition of done:** either a working GraphRAG layer with measured improvement over vector-only on relational queries, or a documented, evidence-based decision that it wasn't worth it for this use case. Both are legitimate, valuable outcomes.

---

### V8 — SaaS-ification (future, post-portfolio)

**Goal:** Not part of the near-term build — noted here so the earlier versions are built with this in mind.

- [ ] Multi-tenant data isolation (per-client vector namespaces/collections)
- [ ] User-facing source upload flow (replace your fixed `data/raw_docs` with a real ingestion API)
- [ ] Per-client provider config (LLM/embedding choice driven by client settings, not a global `.env`) — this is where the V0 provider abstraction pays off directly
- [ ] Per-client ingestion pipeline config, built on the five-seam component breakdown from V4 ("Ingestion as swappable components"): a new institution/client is a new combination of components (which document parser, table formatter, figure-captioning strategy, reference-linking convention, chunking strategy) selected via config, not a new fork of the pipeline code
- [ ] Usage-based billing hooks (tied to the cost tracking from V5/V6)
- [ ] Auth, rate limiting per tenant

**This version isn't scheduled — it's the reason V0's architecture decisions matter now.**

---

## 5. Timeline Summary

```
Aug 11 ───────────────────────────────────────────────── Sep 6 (semester starts) ──────────→
   V0    V1         V2          V3            V4              V5, V6 rolling through semester
  (2d) (4-5d)     (4-5d)      (5-6d)        (5-7d)                V7 opportunistic, V8 future
```

Pre-semester (Aug 11–Sep 6, ~3.5 weeks): target finishing V0–V3 solidly, V4 started or done depending on how V4 goes (it's the hardest one — don't panic if it slips into September).

Post-Sep 6: V5 and V6 continue in parallel with coursework — they're lower-intensity, more "add and measure" than "build from scratch," so they fit around a busier schedule better.

---

## 6. Portfolio Checklist (do this alongside building, not after)

- [ ] Public GitHub repo, clean commit history per version
- [ ] README with architecture diagram (your senior's flowchart, redrawn/adapted), setup instructions, eval results table
- [ ] One blog post: chunking + retrieval decisions, and *why* (V1–V3 territory)
- [ ] One blog post: the LLM provider comparison (Qwen vs OpenAI — cost/latency/quality), from V5
- [ ] One blog post: the table/figure hallucination problem and how you solved it — this is your most differentiated content, since most RAG tutorials never touch this
- [ ] Confirm IP/sharing boundaries with your senior before publishing anything derived from the internship use case — if restricted, rebuild the writeup around a parallel public dataset

---

*Reference this file throughout the build — update checkboxes as you go, and add notes under any version where reality diverges from the plan.*
