# Multi-Modal Ingestion Architecture (Rebuild)

## Status: planning — supersedes the earlier single-source pipeline

This document is the ground-up design for the ingestion pipeline (source
file → text chunks ready for embedding), replacing the earlier
implementation. That implementation is being torn down because it was
tuned against one messy HTML source and several of its components — table
cleaning, chunk boundaries, reference regex — were empirically fitted to
that source's specific quirks, not derived generically.

**Why this rebuild is necessary now:** the product is becoming a SaaS where
users upload their own documents. We can no longer personalize the pipeline
per source — the pipeline has to *detect and adapt* at runtime instead of
assuming anything about the input. That is the single governing principle
behind every decision in this document.

See [docs/study/docling-input-output.md](study/docling-input-output.md) for
background on how Docling itself works (its input/output contract, the
`DoclingDocument` object model) — this document assumes that context and
focuses on what we build on top of it.

---

## 1. Governing principle: detect, don't assume

The old pipeline knew, in advance, that every input came from one HTML
source with no real `<th>` markup, no heading signal, footnote-style
numeric references, and a fixed directory layout. Every one of those "known facts" became a
hardcoded assumption somewhere in the code. None of them hold for an
arbitrary user upload.

The rebuild replaces "hardcoded because we know the source" with "detected
at runtime because we don't." Concretely: format is sniffed, not assumed
from a path pattern; table header structure is trusted from the parser's
own confidence signals, not inferred by a heuristic tuned to one source's
gap; chunking strategy adapts to whether real heading structure exists;
reference-linking tries a set of common conventions rather than one fixed
regex.

---

## 2. Overall pipeline

```mermaid
flowchart TB
    U[User uploads a file] --> DET[Format detection<br/>magic bytes + extension]
    DET --> ROUTE{Route to<br/>DocumentParser impl}
    ROUTE -->|PDF/DOCX/PPTX/XLSX/HTML/image/audio| DOC[Docling-based parser]
    ROUTE -->|txt/md| PASS[Passthrough parser]
    ROUTE -->|unsupported/corrupted| REJECT[Reject early,<br/>report to user]

    DOC --> PD["ParsedDocument<br/>{text, tables, figures}"]
    PASS --> PD

    PD --> TF[TableFormatter seam]
    PD --> FC[Figure captioning seam]
    TF --> ASSETS[Formatted asset text<br/>per table/figure]
    FC --> ASSETS

    PD --> CH[Chunking seam]
    ASSETS --> CH
    CH --> RL[Reference-linking seam]
    RL --> CHUNKS[Chunks + metadata]

    CHUNKS --> EMB[Embed]
    EMB --> STORE[(Vector store /<br/>keyword store /<br/>table store /<br/>figure store —<br/>per-tenant namespaced)]
```

---

## 3. The five seams

Each seam is an ABC + factory (mirroring `LLMProvider`/`get_llm_provider()`
from the query-time providers). Concrete implementations are swappable and
selected per-document at runtime based on detected characteristics, not
per-tenant hardcoding.

### Seam 1 — `DocumentParser`

**Job:** raw uploaded bytes → `ParsedDocument {text, tables, figures}`.

- **Detection, not trust**: sniff format from magic bytes and extension
  together — never trust a user-supplied extension alone.
- **Dispatch**: a registry mapping detected format → implementation.
  Docling covers PDF, DOCX, PPTX, XLSX, HTML, images, and audio (via its
  built-in Whisper ASR pipeline) under a single implementation. Plain
  text/Markdown get a trivial passthrough implementation — reading the
  bytes *is* the result, no parsing needed.
- **`doc_id`** comes from the platform (tenant ID + upload ID), never
  derived from source-specific metadata baked into the file itself.
- **Failure modes to design for from day one** (none of these existed with
  a fixed, pre-vetted corpus):
  - Corrupted or truncated file
  - Password-protected PDF
  - Scanned/no-text-layer PDF needing OCR
  - Oversized file (needs a hard limit + early rejection)
  - Unsupported format
  - Non-English content
  - Macro-bearing DOCX/XLSX (macros must be disabled — a security concern,
    not just a correctness one)

### Seam 2 — `TableFormatter`

**Job:** a parser's raw table structure → clean markdown/text for
embedding, plus the raw structured form for verbatim lookup.

- **Default: trust the parser's own structure signals.** Docling's
  `TableFormer` already flags `column_header`/`row_header` on cells
  directly for most formats (PDF especially, where it's independently
  reconstructing structure anyway) — no need to re-derive this generically.
- **Fallback: the mode-based column-grouping heuristic** built for V3 stays
  as one implementation behind this interface — not deleted, since it's
  real, tested code — but only invoked when the parser's own header
  confidence is low or absent (HTML without `<th>` is the one case we've
  actually proven needs it, not the default case for every input).

### Seam 3 — Figure/image captioning

**Job:** figure image bytes → text description suitable for embedding.

- **No transcript crutch.** The earlier two-tier design leaned on a lucky
  property of two specific slide decks (a hidden accessibility transcript
  next to each slide). Arbitrary uploads won't have this.
  Default becomes the stricter "state every visible number exactly, do not
  infer" prompt — previously the fallback path, now the baseline.
- **Adopt rolling-context captioning**: feed the VLM a window of nearby
  narrative text alongside the image, for topical framing. Without a
  transcript to lean on for numeric accuracy, nearby text becomes a
  genuinely useful signal rather than a redundant one.
- **Open edge case to test explicitly**: vector-graphic charts (drawn as
  lines/shapes, not embedded raster images). Need to confirm whether
  Docling's page rendering captures these, or whether the parser needs a
  forced page-region rasterization fallback for VLM captioning to work at
  all.

### Seam 4 — Reference linking

**Job:** detect in-text mentions of an asset ("Table 2", "see Figure 5.1")
and resolve them to real, known asset IDs.

- **Default: a small set of common numbered-reference patterns**, tried in
  sequence (table/figure/slide/exhibit/appendix numbering) — cheap,
  deterministic, no model call.
- **Explicitly not building a smarter fallback yet.** An LLM-based
  reference-extraction fallback is a plausible future addition, but
  building it now would be speculative — there's no evidence yet for how
  often real uploaded documents fail to match any known convention. Ship
  the regex set, measure the miss rate against a diverse test corpus, then
  decide.

### Seam 5 — Chunking

**Job:** parsed text + formatted assets → chunks sized right for embedding.

- **Adaptive, not one-size-fits-all.** The original asset-boundary +
  capped-leading-context chunker was built specifically because that one
  HTML source carried no heading signal Docling could detect — which
  doesn't generalize.
  Most real documents (PDF, DOCX) do produce real `SectionHeaderItem`
  structure.
- **Default strategy selection**:
  - Heading-aware chunking (e.g. Docling's own `HybridChunker`) when
    reliable heading structure is present.
  - The word-window + forced-asset-boundary + capped-context strategy
    from V3 as the fallback when it isn't — this is exactly the case it
    was built to handle, so it's kept as a real strategy, not the default
    assumption for every document.

---

## 4. Cross-cutting concerns (new requirements from being a SaaS)

The original pipeline was a synchronous CLI script run once against a
fixed local folder. None of the following existed as real requirements
until the product became "arbitrary users upload arbitrary documents."

### 4.1 Async job pipeline, not a synchronous script

```mermaid
stateDiagram-v2
    [*] --> Uploaded
    Uploaded --> Parsing
    Parsing --> Formatting: parse succeeded
    Parsing --> Failed: parse error
    Formatting --> Chunking
    Chunking --> Embedding
    Embedding --> Done
    Embedding --> Failed: transient error (retryable)
    Failed --> Parsing: retry
    Done --> [*]
```

Upload → object storage → queued parse job → format/caption/chunk/embed →
store, with per-document status a user/UI can poll. This also fixes a real
gap observed in the V3/V4 build: a transient Gemini `503` crashed an entire
batch ingestion run because there was no per-document retry — in this
design, a failure is scoped to one document's job, not the whole run.

### 4.2 Per-tenant isolation

Vector/keyword/table/figure stores need a tenant/document namespace, not
one shared global collection. This is the V8 multi-tenancy item from the
roadmap, now a day-one requirement instead of a later one — a SaaS can't
ingest one user's document into a shared index.

### 4.3 Testing strategy must change

A held-out eval on more documents from the same single source proves
nothing about genericity. A diverse test corpus is required before any of this can honestly be called
"generic": a multi-column PDF, a DOCX report, a PPTX deck with charts, an
XLSX export, a scanned/OCR PDF, plain text/Markdown, and an audio file.

### 4.4 Upload-specific security

- Hard file size limits and per-job timeouts
- Sandboxed parser execution — a malicious PDF/DOCX is a real attack
  surface once the source isn't self-controlled
- Macro execution disabled for Office formats
- Per-tenant rate limiting on uploads

---

## 5. Known RAG failure modes to design against now, not retrofit later

A number of general RAG failure modes (surfaced while comparing notes
against another agent's review — see the earlier discussion) are cheap to
prevent *at ingestion time* and expensive to fix afterward, because fixing
them after the fact means re-ingesting every document. These aren't new
seams — they're specific data/metadata decisions each seam above needs to
make room for from the start.

### 5.1 Keep Docling's provenance data instead of discarding it

Every item Docling extracts carries `prov` — page number, bounding box,
character span. The V3 pipeline never used this; it was cheap to ignore
with a fixed, already-vetted corpus. It stops being ignorable once users
need to trust the system: citation ("this number came from page 4, this
row") and verification defenses against table hallucination both require
this data to already be attached at ingestion time. Carry it through into
chunk metadata now, even if nothing consumes it yet.

**This is what makes Gemini/ChatGPT-style source citations possible**, and
it's worth being explicit about the mechanism, since it spans past
ingestion into generation:

1. **Ingestion** (this document's scope): each chunk's metadata carries
   source filename, page number, section/heading path, and table/figure ID
   — the `prov` data above, carried through untouched.
2. **Retrieval**: no extra work — this metadata already rides along with
   whatever chunks get retrieved.
3. **Generation**: the LLM is asked to reference *which chunk it used* (a
   chunk ID/index), never to write the citation text itself. The
   application layer resolves that ID back to the stored metadata and
   renders the real "Source: filename, page 4" string. Letting the model
   generate citation text directly is how citations end up hallucinated or
   misattributed — it should only ever point at an ID, and the app looks up
   the truth.
4. **Optional verification**: a cheap check (text overlap, or a second
   lightweight LLM call) that the cited chunk's content actually supports
   the claim, before it's shown as a citation — catches the model citing
   the wrong chunk even when the right one was retrieved.

Steps 3–4 belong to the generation graph, not this ingestion pipeline, but
they only work at all if step 1 happened — which is why this is listed as
an ingestion-time concern.

### 5.2 Store tables in a structured form, not just markdown text

Markdown is what gets *embedded*, but it shouldn't be the only thing
*stored*. A future generation-time defense against arithmetic hallucination
(have the LLM write extraction/aggregation code against the table instead
of doing math itself, then execute it) needs a queryable structured
representation — the real `table_cells` grid, not a flattened markdown
string. `TableStore` should persist both: markdown for the lossy embedded
summary, and the structured grid for anything that needs to compute over
real values later.

### 5.3 Link footnotes to the content they qualify

A chart or table cell with an asterisk pointing to "*Excludes international
sales" is actively misleading if that footnote ends up in a different chunk
than the number it qualifies. This is a natural extension of the seam 4
reference-linking work — not just "Table N" style numbered references, but
footnote markers resolved to their footnote text and spliced alongside the
content they annotate, at ingestion time.

### 5.4 Give chunks a parent-section link

Small, precise chunks are right for search matching but wrong for a broad
question ("give me an overview of X") — the retrieved chunk is too narrow
to answer it well. The fix (parent-document retrieval: match on a small
chunk, but feed the LLM its full surrounding section) only works if each
chunk was tagged with a reference to its parent section *when it was
created*. Add a `parent_section_id` to chunk metadata now, in the chunking
seam, even before any retrieval logic uses it.

### 5.5 Store figure images for direct UI display, not just captioning

Today `FigureStore` holds raw bytes for the vision model to caption. A user
wants to *see* the chart alongside an answer, not just read a paraphrase of
it — this means the storage layer needs to keep the image accessible via a
stable reference (URL/blob reference), not just as an ephemeral input to a
captioning call. Cheap to do now, awkward to retrofit once figures are only
persisted as captions.

### 5.6 Emit ingestion-time quality signals

The "silent degradation" failure mode (system works at launch, degrades
months later as input documents drift, nobody notices because nothing
throws an error) is easiest to catch at the source: have each seam emit a
confidence/quality signal per document — OCR fallback triggered, table
header confidence, parser failure rate, whether heading-aware or fallback
chunking was used. Log these from day one so degradation shows up as a
trend before it shows up as a support ticket.

### 5.7 Already covered by choosing Docling — worth stating explicitly

Multi-column reading-order corruption (a naive parser reading left-to-right
across the whole page width, blending two columns into one garbled
sentence) is a real, well-documented failure mode — but it's the reason
Docling's layout-aware extraction (DocLayNet detecting real column/region
boundaries before text order is decided) was chosen over a naive
text-extraction library in the first place. No new work needed here; worth
recording so the reasoning isn't lost.

---

## 6. Deferred concerns — full design discussion

These six items don't have working code yet and mostly live outside this
document's strict scope (ingestion) — but each was flagged as a real gap,
and "deferred" should mean *scoped and designed*, not *ignored*. Working
through the edge cases now, while nothing is built, is cheap. Discovering
them after the SaaS has real tenants is not.

### 6.1 Multi-hop queries

**Failure mode:** "Did the company in Document A's contract ever partner
with the CEO named in Document B?" A single vector search fails here
because the query text doesn't closely resemble either source document —
the answer only exists as a combination of two separately-unremarkable
facts.

**Two design options, not equally weighted:**

- **Query decomposition** (lighter): an LLM step breaks a compound question
  into independent sub-queries, each retrieved separately, results merged
  before final synthesis. This slots naturally into the existing agentic
  retry loop from V2 — extend it with a decomposition step triggered when
  the evaluator judges a query "compound" rather than "unanswered."
- **GraphRAG** (heavier): an entity-relationship graph built at ingestion
  time, enabling explicit traversal instead of stacked vector search.
  Already flagged in the original roadmap (V7) as optional and
  evidence-gated — that framing still holds. Don't build this by default.

**Edge cases:**
- Decomposition can explode into too many sub-queries — cap the count
  (e.g. 3) and fall back to a safe decline past that, rather than trying to
  merge an unbounded number of retrieval results into one context.
- A sub-query might still match nothing — this isn't fully solvable at the
  retrieval layer; the existing safe-decline behavior is the correct
  backstop, not a bug to chase away.
- **Hard tenancy boundary worth stating explicitly**: multi-hop reasoning
  can only span documents within *one tenant's* namespace. This needs to be
  a structural guarantee, not just an assumption — a decomposition step
  must never be allowed to route a sub-query outside the requesting
  tenant's own document set.

**Recommendation:** build query decomposition as a retrieval-time extension
of the existing agentic loop (no new storage needed). Leave GraphRAG
optional. The one ingestion-time hook this implies: capture lightweight
document-level metadata (title, doc type, top entities) during parsing, so
a future decomposition/routing step has something to filter on — cheap to
add now, awkward to backfill later.

### 6.2 Parent-document retrieval

**What counts as "parent" depends on which chunking strategy applied:**
- Heading-aware chunked documents: the nearest enclosing
  `SectionHeaderItem`'s span.
- Fallback-chunked documents (no heading signal, per Seam 5's fallback
  strategy): there's no natural section boundary. Pragmatic default —
  parent means a fixed window of N surrounding chunks, not "the whole
  document" (too large) or "no parent" (defeats the feature for exactly
  the documents that need it most).

**Storage decision:** don't duplicate storage. Reconstruct parent text at
retrieval time by fetching every chunk sharing the same `parent_section_id`
and concatenating in `chunk_index` order — this only works because chunk
order is already preserved, which it is.

**When to trigger expansion:** not on every retrieval — that defeats the
precision small chunks were built for. Trigger it when the evaluator's
insufficiency signal looks like "too narrow" rather than "absent" (a
distinction the existing evaluator node would need to make explicitly,
not just a binary sufficient/insufficient call).

**Cap risk:** a reconstructed parent section can be large enough to blow
the context budget on its own. Reuse the existing word-budget logic from
`build_context`; if a parent exceeds budget, summarize it rather than
truncate blindly — truncation risks cutting exactly the part that made it
relevant.

### 6.3 Table-math sandboxing

**The idea:** never ask the LLM to compute over table numbers directly;
have it write extraction/aggregation code against the structured table data
(from 5.2) and execute that code, so arithmetic is done by a real
interpreter, not token prediction.

**Security is the real cost here, not a footnote:** LLM-generated code
execution is an attack surface — document content itself could contain a
prompt-injection attempt trying to get malicious code emitted. Execution
must be sandboxed hard: no network access, capped CPU/memory/time, no
filesystem access beyond the specific table(s) passed in. A real subprocess
or container-level sandbox (or a WASM-based Python like Pyodide) — never a
bare `eval()` in the main process.

**Multi-table joins:** a question may need two tables combined (e.g.
revenue by segment + total revenue) — the sandbox needs access to every
structured table from the retrieved context as named data, not just the
top-ranked one.

**Failure handling:** generated code can reference wrong column names or
throw errors — needs a bounded retry loop feeding the error back to the
LLM (same defensive shape as the existing evaluator/retry loop), with a
safe decline if retries are exhausted.

**Recommendation:** scope this explicitly as a generation-layer feature for
later (V6-ish), gated on 5.2's structured table storage already existing.
The sandbox technology choice is an open question deserving its own
research pass — not resolved here, and shouldn't be guessed at while this
document is still at the design stage.

### 6.4 Citations — remaining edge cases beyond the 5.1 mechanism

- **Dedupe by source, not by chunk.** Several chunks can cite the same
  (doc, page) — a citation list should show that once, not once per chunk.
- **Injected reference content needs its own provenance.** When
  `context.py` injects a `ref_table_id`/`ref_figure_id` asset that wasn't
  directly embedded in the chunk, that asset's citation must be tracked
  separately from the chunk's own primary source — the generator might cite
  the injected table specifically, not the surrounding prose.
- **The UI needs the actual asset retrievable by ID at display time** —
  this is exactly why 5.5 (persist figure images for direct display, not
  just as captioning input) matters; citations are the concrete feature
  that makes that storage decision pay off.
- **Remaining work is at the generation layer, not here**: structured
  output requiring `{claim, chunk_ids used}` rather than freeform text with
  inline citation markers — parsing citation markers out of LLM prose is
  fragile; requiring a structured pointer isn't.

### 6.5 Continuous eval / drift detection — SaaS changes the constraints

The original roadmap already planned this (V5: Langfuse tracing, RAGAS
faithfulness/precision/recall, custom tabular-accuracy eval). What's new
now that this is a SaaS with real user-uploaded documents:

- **Production query/context logs now contain potentially sensitive user
  content.** Can't pipe raw queries and retrieved context into an eval
  dashboard without a privacy story — either explicit per-tenant consent
  for sampling, redaction before logging, or restricting real automated
  eval to an internally maintained golden-set corpus and treating
  live-usage monitoring as aggregate-metrics-only (latency, cost, decline
  rate — never stored content).
- **Per-tenant breakdowns matter.** A single blended faithfulness score
  across all tenants can hide one tenant's degraded experience inside an
  average that still looks fine.

**Recommendation:** carry V5's plan forward as-is technically, but add a
data-handling policy as an explicit requirement now — this wasn't a
consideration back when the corpus was a handful of public documents.

### 6.6 Genericity is currently unproven — the test corpus is the actual deliverable

Nothing in this document has been validated against a real diverse
document yet. A concrete corpus, not a hypothetical one, is needed:

- Multi-column PDF — a freely-licensed arXiv paper is an easy, realistic
  source.
- DOCX report — author one or use a public template.
- PPTX deck with real charts — any real deck with charts and speaker
  notes, so the figure-captioning and transcript paths both get exercised.
- XLSX export — straightforward to author a sample.
- Scanned/OCR PDF — a genuinely scanned document, to exercise the OCR path
  specifically (this path is untested currently).
- Plain text/Markdown — trivial, but still needs a pass through the
  passthrough parser to confirm it works.
- One audio file — even a short synthetic one (TTS-generated is fine for a
  first pass), to exercise Docling's ASR pipeline end to end.

**Recommendation:** build this corpus as the literal first deliverable of
Phase 1 — before writing the `DocumentParser` ABC's first line — so
implementation is tested against real diversity from the start. Each
phase's acceptance criterion should be "parses correctly across every
corpus document," not "parses correctly on the one document I tried."

---

## 7. Implementation phases

Build order follows the dependency chain — everything else depends on
Seam 1, so it goes first. Each phase should ship against real, diverse
test documents before moving to the next, not just one source's corpus.

0. **Diverse test corpus** (per 6.6) — assembled *before* any seam is
   coded, so every phase below is validated against real format diversity
   from its first commit, not retrofitted later.
1. **Seam 1 — `DocumentParser`** ABC + factory, format detection/dispatch,
   Docling-backed implementation, passthrough implementation for
   text/Markdown, corrupted/unsupported-file handling.
2. **Seam 2 — `TableFormatter`** ABC + factory, structure-confidence-based
   default, mode-based heuristic retained as fallback implementation.
3. **Seam 3 — Figure captioning** ABC + factory, transcript-free default
   prompt, rolling-context enrichment.
4. **Seam 5 — Chunking** ABC + factory, heading-aware default,
   asset-boundary fallback retained from V3.
5. **Seam 4 — Reference linking** ABC + factory, common-pattern regex set.
6. **Cross-cutting**: async job pipeline, per-tenant storage namespacing,
   eval harness, upload security hardening.

---

## 8. Document lifecycle & operational concerns (missing layer, added on review)

Everything above is about parsing a document correctly once. None of it
addresses what happens to a document *over time* — and for a SaaS with real
tenants, that's day-one behavior, not a later concern.

### 8.1 Re-upload / versioning

A user re-uploads a corrected version of a document. Without an explicit
policy, the new content just adds chunks alongside the old ones — retrieval
then returns stale and current numbers side by side with no way to tell
which is which, which is worse than not having the update at all.

**Required:** detect re-upload (tenant + filename, or a content hash, as
the matching key), and supersede — mark the prior document's chunks
inactive (or delete them) as part of the new ingestion job, atomically with
the new content becoming live. Never let both versions be simultaneously
retrievable.

### 8.2 Deletion / right-to-be-forgotten

A user deletes a document. This needs to propagate to *every* store it
touched — vector store, keyword store, table store, figure store — not
just the primary record. Partial deletion (e.g. vectors removed but a
table's raw markdown left behind in `TableStore`) is a real compliance
problem, not just a cleanliness one, once real user data is involved.

**Required:** a single deletion path keyed by `doc_id` that fans out to all
stores, and is itself idempotent (safe to run twice if a prior deletion
attempt partially failed).

### 8.3 Idempotent retries

The async job pipeline (4.1) retries a failed document — but retrying must
not produce duplicate chunks. The old pipeline got this right incidentally
(deterministic `{doc_id}-{index}` chunk IDs + upsert semantics on the
vector/keyword stores) — this needs to be a stated requirement of the new
pipeline's design, not a property that has to be rediscovered by accident
a second time.

### 8.4 Partial success, not just success/failure

The real Gemini `503` bug crashed figure captioning after 4 of 13 figures
succeeded. Per-document retry (4.1) fixes the blast radius, but doesn't
answer: what does "done" mean if 2 of 10 figures never caption
successfully after retries are exhausted?

**Required:** an explicit partial-success state. A document with some
failed assets should become searchable on what did succeed, carry a
"partially processed" status, and retry the specific failed assets in the
background — not block the entire document indefinitely on one flaky
figure caption call.

### 8.5 Cost / abuse control at ingestion time

Ingestion has a real per-page cost (vision API calls, LLM summarization
calls). V8's "usage-based billing" is a *billing* hook — it doesn't stop a
tenant from uploading unbounded volume and running up cost before any bill
is ever generated. Ingestion-time quotas/throttling per tenant are a
distinct requirement from billing, needed to cap exposure, not just measure
it after the fact.

### 8.6 Locale and numeric-format edge cases

Non-English content was already flagged as a parser failure mode (Seam 1),
but a subtler case was missed: locale-dependent number/date formatting
(decimal comma vs. period, DD/MM vs. MM/DD dates). A table can be
*structurally* parsed correctly and still have its numbers silently
misread if locale isn't accounted for — directly relevant given "zero
hallucinated numbers" is the system's core bar, not a nice-to-have.

### 8.7 Docling's CPU-only throughput at real scale

CPU-only inference (DocLayNet + TableFormer) was a genuine strength for a
single-user, no-GPU project — it's a potential bottleneck once ingestion
volume is real SaaS traffic instead of a handful of test documents. Not a
reason to abandon Docling (the accuracy case from
[docs/study/docling-input-output.md](study/docling-input-output.md) still
holds), but a known tradeoff to revisit under real load — a worker pool
sized for CPU-bound throughput, or reconsidering GPU inference at scale —
rather than a surprise discovered after tenants are already depending on
it.

---

## 9. Carried forward from the original roadmap

The pre-SaaS roadmap (`agentic-rag-roadmap.md`, V5–V8) already anticipated
some of this before the pivot. Nothing below is new — it's what's still
correct and should stay in scope, now reframed as day-one-relevant instead
of "later."

- **V5 (Evaluation Harness)** — Langfuse tracing, a 30–50 Q/A golden set
  covering text/tables/figures, RAGAS wiring, custom tabular-accuracy eval.
  Still the right plan; see 6.5 for the added privacy constraint SaaS
  introduces on top of it.
- **V6 (Scale & Hardening)** — embedding cache (don't recompute unchanged
  docs), response cache, FastAPI rate limiting/concurrency handling, batch
  ingestion (adding one doc shouldn't require re-running everything), retry
  with backoff on LLM failures, cost tracking. All of this maps directly
  onto the async job pipeline in Section 4.1 — it was already the right
  shape, just not built as async-first before.
- **V7 (GraphRAG)** — kept exactly as originally scoped: optional,
  evidence-gated, only if a real use case shows genuinely relational
  questions vector search can't answer. See 6.1 — this is the heavier of
  the two multi-hop options, not the default one.
- **V8 (SaaS-ification)** — this is no longer a future version, it's now
  the frame the whole document sits inside. Two items from it worth
  restating explicitly since they're easy to lose track of:
  - **Per-client provider config** (V0's original abstraction paying off):
    if tenants can choose different embedding models, ingestion must embed
    each tenant's documents with *that tenant's* chosen model — a query
    embedded with a different model than its documents were indexed with
    won't retrieve correctly. This is a real constraint on how per-tenant
    config is allowed to vary, not just a nice-to-have.
  - **Per-client ingestion pipeline config** — this document's whole seam
    breakdown *is* the mechanism for this item: a new tenant is a chosen
    combination of seam implementations, not a pipeline fork.

---

*This document will be updated as each phase is implemented and validated
against real diverse documents — treat it as a living design doc, not a
frozen spec.*
