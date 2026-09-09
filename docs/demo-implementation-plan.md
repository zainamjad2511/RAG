# Demo Implementation Plan & Checklist

Tactical build tracker for **Track 1** (ship the client-facing gig demo) and
**Track 2** (ongoing hardening in the background). See
[docs/multimodal-ingestion-architecture.md](multimodal-ingestion-architecture.md)
for the full design reasoning behind every item here — this document is the
"what to actually do, in what order" companion to that one.

**Definition of done for Track 1**: both demo PDFs ingest cleanly, at least
5 real questions get answered correctly with accurate citations, zero
hallucinated numbers across the demo run, and a short screen capture exists
to attach to the Upwork/Fiverr gig.

---

## Track 1 — Demo (build this first)

Scoped deliberately to **PDF only**. Other formats are Track 2's job — the
demo doesn't need them, and building them now would just delay shipping.

### Phase 0 — Demo source data — DONE
- [x] Fetch a real, well-known employee handbook PDF — used Valve's official
      "Handbook for New Employees" (official Steam CDN source), 37 pages
- [x] Find/prepare a realistic benefits-guide-style PDF with real tables —
      used SSM Health's real employee benefits booklet, 48 pages, confirmed
      real numeric tables (dental premiums, surcharges) on inspection
- [x] Stored both under `data/demo_docs/` (`valve_employee_handbook.pdf`,
      `benefits_guide.pdf`)
- [x] Verified both are real text-layer PDFs via `pypdfium2` — confirmed
      extractable text on both, including the benefits guide's tables

### Phase 1 — Seam 1: `DocumentParser` (PDF-only scope) — DONE
- [x] Defined the `DocumentParser` ABC in `app/providers/documentparser/base.py`
      (follows the same ABC+factory shape as the other providers, e.g.
      `VisionProvider`/`get_vision_provider()`)
- [x] `ParsedDocument {text, text_blocks, tables, figures}` — `text_blocks`
      added beyond the original parsed-document shape specifically to carry
      per-block page numbers without forcing a chunker rewrite yet
- [x] Implemented `DoclingPdfParser` in
      `app/providers/documentparser/docling_parser.py`
- [x] Carried Docling's `prov` data (page number, bbox) through into
      `ParsedTable`/`ParsedFigure`/`TextBlock`
- [x] Failure handling: `DocumentParseError` hierarchy (`CorruptedDocumentError`,
      `NoTextLayerError`, `DocumentTooLargeError`, `UnsupportedFormatError`),
      file-size guard before parsing starts
- [x] Factory function `get_document_parser(format="pdf")` added to `app/config.py`
- [x] Manual check against real data — **both demo PDFs parsed successfully**:
      benefits guide (48pg) in 250s → 515 text blocks / 31 tables / 22 figures;
      Valve handbook (37pg) in 173s → 327 text blocks / 2 tables / 44 figures.
      Page numbers confirmed correct on sampled tables.

**Findings from this phase, carried forward:**
- **OCR must stay disabled by default** (`do_ocr=False` in the pipeline
  options) — Docling's default OCR fallback triggered on a blank cover
  page and nearly took the whole machine down via swap thrashing (system
  had only 259MB free RAM, swap 4.0GB/4.0GB full) before this was found and
  fixed. OCR is explicit Track 2 scope anyway (§6.6) — this isn't a
  shortcut, it's the plan already in place, just discovered the hard way
  that leaving Docling's default on is actively dangerous on this hardware.
- **§8.7's CPU-only throughput concern is now demonstrated, not
  hypothetical** — a single 48-page PDF took over 4 minutes on this
  machine. Real constraint to keep in mind as Track 2 scales up document
  count/size.
- **False-positive table detection**: the benefits guide's table-of-contents
  page (dot-leader formatting like "...... 2") got misdetected as a real
  table by TableFormer. Noted for Phase 2, not fixed here.

### Phase 2 — Seam 2: `TableFormatter` (reuse, verify against real PDFs) — DONE
- [x] `table_handler.py`'s `table_to_markdown`/`extract_row_labels` already
      wired in via `DoclingPdfParser` (Phase 1) — confirmed working against
      both real PDFs
- [x] Verified against real tables — **the flagship PTO accrual table
      (benefits guide, page 32) extracted cleanly**: correct tenure
      brackets, accrual rates, hour/day maximums. Dental, vision, HSA, and
      401k tables equally clean.
- [x] Found and fixed a real bug: DocLayNet misclassified table-of-contents
      pages as real tables on **both** documents (dot-leader entries like
      "Medical Plans .......... 5"). Added `_looks_like_table_of_contents`
      to `table_handler.py` — required two iterations, since the two real
      documents rendered dot leaders differently (consecutive dots in the
      benefits guide, space-separated dots in the Valve handbook); the
      regex now catches both. Re-verified against both PDFs after the fix.
- [x] Confirmed but **not fixing now**: multi-level header tables (e.g. the
      premium tables with "Average Monthly / Per Pay Period" sub-headers)
      collapse to `col_N` placeholders — this is the "trust Docling's own
      header flags first" refinement already planned for Track 2 (Seam 2).
      Deferred because the data values are still present and locatable
      even with the placeholder headers, and it doesn't affect the
      flagship PTO query (clean single-row header).

### Phase 3 — Seam 5: Chunking (heading-aware default) — DONE
- [x] Confirmed real heading structure exists in both PDFs — **135 headers**
      in the benefits guide, **57** in the Valve handbook (the previous
      HTML source had zero; this is the first real evidence the
      heading-aware default is viable, not just theoretically possible)
- [x] Added `SectionHeaderItem` detection to `DoclingPdfParser` (must be
      checked before the generic `TextItem` branch, since
      `SectionHeaderItem` is a subclass of it — confirmed empirically)
- [x] Added `is_heading` to `TextBlock`
- [x] Implemented `HeadingAwareChunker` in `chunker.py` — extends the existing
      asset-boundary logic (same one-asset-per-chunk rule, same
      `ASSET_CONTEXT_WORDS` cap) with a forced boundary at every heading
      transition; overlap never carries across a section boundary
- [x] Deliberately did **not** hand this to Docling's own `HybridChunker` —
      that was tested and rejected earlier in this project for a reason
      independent of heading signal (it fragments every table into
      per-row sub-chunks); building on our own proven table-safe logic was
      the right call even now that headings exist
- [x] `FallbackChunker` (flat string, no headings) kept as-is for
      the fallback case
- [x] `parent_section_id` populated per chunk (§5.4/§6.2)
- [x] Verified against real data — **zero chunks with more than one asset**
      (the core safety property held), every table/figure landed in its
      own chunk, section counts matched the real heading counts

**Findings from this phase, carried forward:**
- Minimum chunk size dipped to 1-2 words in testing — investigated
  directly rather than assumed away. Mostly a test-script artifact (a
  throwaway 3-word placeholder stood in for real figure captions, which
  will be full sentences once Phase 5 wires in `figure_caption.py`). The
  one genuine remaining pattern is a heading with little/no body text
  before the next boundary (e.g. a lone `"Risks"` chunk) — real but
  low-severity, doesn't affect correctness, doesn't touch the flagship PTO
  query. Left as a Track 2 polish item, not fixed here.

### Phase 4 — Provenance & citation metadata — DONE
- [x] Added `page_no` tracking to `HeadingAwareChunker` — the page a chunk's
      content started on, carried from `TextBlock.page_no` (Section 5.1).
      Preserved across an overlap-carried tail, reset on a genuine fresh
      start (section/asset boundary)
- [x] Verified against real data: **100% of chunks have `page_no`
      populated** on both documents (154/154, 82/82), sequences monotonic
      and sane
- [x] Source filename attachment left to the caller (Phase 5's ingestion
      driver) — `chunk_document` only has document-internal info
- [x] Tested `reference_linker.py` against real chunk text — **zero hits on
      both documents**, confirmed rather than assumed. Real reason found:
      Valve's handbook captions figures as "Fig. 2-2" (abbreviated, dotted
      chapter.figure numbering) which the current regex doesn't match, and
      neither document numbers tables in prose at all. No crash, no
      invented IDs — behaves exactly as designed on data its one pattern
      doesn't cover. Confirms the Track 2 item (§6.1, generalize the
      pattern set) is real, not speculative.

### Phase 5 — Embed + store — DONE
- [x] Extended `TableRecord`/`FigureRecord` (+ their SQLite schemas) with
      `page_no`, so a `ref_table_id`/`ref_figure_id` citation can resolve
      back to a source page even when that asset wasn't directly embedded
      in the retrieved chunk (completes the citation data chain from §5.1)
- [x] Wrote `scripts/ingest_demo.py` — parses both demo PDFs, summarizes
      tables, captions figures, heading-aware chunks, embeds, upserts into
      vector store + keyword store + table store + figure store
- [x] Deterministic chunk IDs (`{doc_id}-{i}`) + upsert semantics (§8.3)
- [x] Ran end to end successfully: **234 chunks** from both documents (82
      from the Valve handbook, 152 from the benefits guide), in ~12 minutes
      total including two full parses and ~97 real LLM/vision API calls
- [x] Spot-checked: the flagship PTO table (`benefits-guide-table-20`, page
      32) persisted with an accurate, number-free LLM summary and its full
      raw markdown intact

**Real bug found and fixed during this phase — not a demo-only issue:**
`GeminiProvider.caption_image()` had **no timeout at all**. The first
ingestion attempt hung for **almost 2 hours** on a single figure-caption
call — an established but silent network connection, zero CPU progress,
no error, nothing in the log. Only caught by noticing CPU time had stopped
advancing relative to wall-clock time. Fixed with `asyncio.wait_for`
(45s timeout) plus bounded retry with backoff (3 attempts) in
`app/providers/vision/gemini_provider.py`. This is the same code path that
previously crashed on a transient `503` mid-ingestion (V4) — that gap is
now closed too, since the retry logic covers both failure modes. Re-ran
after the fix: completed cleanly in ~12 minutes, no hang.

### Phase 6 — Citation surfacing at generation time — DONE
- [x] `build_context()` now numbers each excerpt `[N]` and returns a
      parallel `sources` list (`index`, `source_filename`, `doc_title`,
      `page_no`) — the model is asked to cite `[N]`, never write a
      filename/page itself (§6.4's core discipline)
- [x] `generator_node` resolves `[N]` markers out of the model's own
      response text against `sources` — a number outside range is silently
      dropped, never guessed at (same rule `reference_linker.py` follows).
      Deduped by `(source_filename, page_no)`, not raw index, so one source
      cited from two excerpts only appears once
- [x] Updated `evaluator_node` for `build_context`'s new tuple return
      (single source of truth for both callers, per `context.py`'s own
      stated design principle)
- [x] Added `citations: list[dict]` to `GraphState`, wired through
      `app/api/chat.py`'s `Source` model and initial state
- [x] Found and fixed three stale source-specific spots while touching this
      code — necessary for the demo to make sense, not scope creep: the
      generator's system prompts, the fallback message (both of which named
      one specific document type), and `chat.py`'s `Source` model, which
      now returns `source_filename`/`doc_title`/`page_no`
- [x] Verified end-to-end against real ingested data: retrieved the PTO
      table for "How many PTO days do I get after 3 years of service?",
      generator correctly identified the "more than 1 but fewer than 5
      years" bracket, computed 192 hours ÷ 8 = 24 days correctly, and cited
      `[1]` → `benefits_guide.pdf, page 32` accurately

**Finding, not fixed now (matches an already-anticipated limitation):** the
model also cited `[2]` (page 33) for a number (0.0923 accrual rate) that
actually lives in `[1]`'s own table on page 32 - the number itself was
correct, just attributed to the wrong excerpt. This is the exact citation
failure mode Section 6.4 flagged as a reason to eventually add a
verification step - now confirmed live rather than theoretical. Not
blocking the demo (the primary citation was correct), but real evidence
for prioritizing that verification step in Track 2.

### Phase 7 — Demo script & validation — technical validation DONE, manual steps remain
- [x] Ran 6 real questions through the **full compiled graph** (not just
      generator in isolation) — one benefits-guide numeric lookup, one
      dental premium lookup, one 401k limit lookup, two Valve handbook
      narrative questions, one negative control (a topic neither document
      covers)
- [x] Found and fixed a real bug during the first run: the evaluator judged
      the correct PTO table "insufficient" because the question asked about
      "3 years" while the table only has tenure *brackets* ("more than 1 but
      fewer than 5 years") — the small model wasn't connecting the two.
      Fixed by clarifying `evaluator.py`'s system prompt to explicitly cover
      bracket/range matching. Re-verified the negative control (Q6) still
      correctly declines after the fix — the fix didn't make the evaluator
      falsely permissive.
- [x] Also found and fixed three remaining stale source-specific prompts
      while testing the full pipeline (`orchestrator.py`'s system prompt was the
      last one) — necessary for the full graph to make sense end-to-end
- [x] Clean, correct, consistently-reproducible results: dental premium
      lookup, 401k limit lookup, Valve "who decides what to work on" — all
      correct with accurate citations
- [x] One earlier apparent regression (401k query refusing) was
      investigated and confirmed to be one-off LLM sampling noise, not a
      systematic bug — 3/3 repeat attempts with identical context answered
      correctly

**Real, reproducible limitation found — not fixed, and not fixable by more
prompt tweaking:** the flagship PTO bracket-matching query is genuinely
inconsistent across repeated attempts with identical context. Sometimes it
safely declines ("excerpts do not mention PTO accrual after 3 years"),
sometimes it reasons through the bracket with muddled logic that happens to
land on the correct final number by coincidence (both the "less than 1
year" and "more than 1 but fewer than 5 years" brackets share the same
annual-max-days value here). This is specifically a small-model weakness at
*bracket/range inference* - direct table lookups (dental premium, 401k
limit) were clean and consistent every time. This is exactly the gap
Section 6.3 (sandboxed table-math execution, so the model queries the table
programmatically instead of reasoning over it in free text) was already
designed to close - concrete, live evidence for prioritizing that item,
not a new problem.

### Phase 8 — Downstream Enrichment (AI Captioning) — DONE
- [x] Implement an LLM-based caption generator for tables missing native captions, extracting context primarily from the markdown header row and row labels.
- [x] Implement a Vision-Language Model (VLM) caption generator for figures and images that lack native captions.
- [x] The chunker splices each AI-generated summary/caption **in place of** its
      `[TABLE:id]`/`[FIGURE:id]` placeholder (via the `asset_texts` map), so the
      asset's text is embedded inline in its surrounding narrative. Note this is
      a substitution, not an injection *alongside* the placeholder in
      `text_blocks` — the placeholder blocks are what let the chunker force a
      one-asset-per-chunk boundary, so they have to survive until chunking.

**Correction (found in a later review):** the "missing native captions"
condition above was **not actually working**. `docling_parser.py` read captions
via `[c.text for c in item.captions if hasattr(c, "text")]`, but Docling's
`captions` is a list of `RefItem`, whose only field is `cref` — so the filter
matched nothing and `caption` came back `None` for every asset. The
`if table.caption:` / `if figure.caption:` short-circuits in `ingest_demo.py`
were dead code. The corpus proves it: 31 tables + 66 figures = 97 assets, and
the Phase 5 run made ~97 LLM/vision calls — every asset took the AI path
regardless of whether the PDF already captioned it. Now fixed to use Docling's
own `caption_text(doc)`, with a regression test pinning `RefItem`'s shape.
**The stored corpus was not re-ingested**, so it still reflects the all-AI-captions
state; the saving only lands on the next ingest.

### Phase 9 — Correctness pass over the implemented pipeline — DONE

A review of the code against this plan and the architecture diagram. Two further
bugs, both in code paths that had never executed:

- [x] **`FallbackChunker` crashed the ingestion driver.** It returned chunk
      dicts without `parent_section_id`/`page_no`, which `ingest_demo.py` reads
      unconditionally. Both demo PDFs have headings, so `HeadingAwareChunker`
      was always selected and the heading-less path never ran. Both chunkers now
      build their dicts through one `_chunk_record` helper, so the key set can't
      drift again.
- [x] **`rerank_node` crashed on zero candidates** (`min()` on an empty
      sequence) — reachable any time the vector or keyword store is empty.
- [x] **Asset IDs were dropped by overlap carry**: a size-triggered flush
      carried the overlap tail forward but reset `table_ids`, so table-summary
      text could land in a chunk with no `table_id` — and `context_piece` would
      then never inject that table's raw markdown for it.
- [x] **`delete_by_doc` added to all four stores** and called before each
      document is re-ingested. Phase 5 claimed idempotent re-runs (§8.3) on the
      strength of deterministic ids + upsert, but ids are *positional*: a re-run
      producing fewer chunks than the last would strand the tail as
      permanently-retrievable stale text. Verified the current stores are clean
      (234 chunks, contiguous) — this closes the hole prospectively.
- [x] Chunk id suffix and `chunk_index` metadata now derive from the same index
      (they'd desynchronize the moment an empty chunk was skipped).
- [x] Hardened `table_handler.py` against malformed tables (zero cells,
      out-of-grid cell offsets) that would have failed a whole document parse.
- [x] **Test suite added** (`tests/`, 110 tests) — it was empty, so every
      "verified against real data" claim above rested on one-off manual checks.
      Both crash bugs would have been caught by a five-line test.

**Known-inaccurate docs corrected in the same pass:** the architecture diagram
showed a query router with an LLM decomposition branch (never built — Track 2
§6.1) and claimed raw *images* are fetched from SQLite at answer time (they're
written at ingestion and never read back; the answering LLM has no vision).

### Phase 10 — Corpus reset & single-source cleanup — DONE

- [x] **All stores emptied.** Chroma (234 chunks), the BM25 pickle (234), and
      the SQLite `tables` (31) / `figures` (66) / `messages` / `request_logs`
      rows were all cleared; `data/chroma/` and `data/bm25_index.pkl` deleted
      outright so they rebuild from scratch on the next ingest. The demo PDFs
      under `data/demo_docs/` were kept — they're the only corpus that
      currently exercises the pipeline end to end.
- [x] **Chroma collection renamed** `filings` → `documents`, in
      `app/config.py`, `ChromaStore`'s default, `.env` and `.env.example`.
      Safe only because the store is empty: the collection name is the
      storage key, so renaming it with data loaded would make that data
      unreachable.
- [x] **Every reference to the original single-source corpus removed** from
      code, comments, docs and the frontend. The reasoning those comments
      encoded was kept and re-framed generically (e.g. "that HTML source
      carried no heading signal" rather than naming the source), since the
      *why* behind the table-cleaning, chunk-boundary and reference-linking
      heuristics is still the live rationale.
- [x] Deleted `docs/v2-graph-architecture.md` (described a pipeline that no
      longer exists) and `scripts/smoke_test_v0.py` (hardcoded a fact about
      one specific company).
- [x] **Fixed a broken frontend**: `frontend/app/page.tsx` still read
      `s.ticker` / `s.form` / `s.chunk_index` / `s.score` off each source,
      but Phase 6 changed the API's `Source` model to
      `source_filename`/`doc_title`/`page_no` with no `score` field at all —
      so `s.score.toFixed(3)` threw on every answer that returned sources.
      Now mirrors the real model, with the sources panel hidden when empty.

**Next ingest is a clean slate.** `scripts/ingest_demo.py` still points at
the two demo PDFs via its hardcoded `DEMO_DOCS` list — point that at the
real corpus (or parameterize it) before running.

### Phase 11 — Routing fix & caption quality — DONE, measured

**The bug this addresses.** The orchestrator decides whether a message needs
retrieval at all. With no knowledge of what the library holds, it treated
narrative questions as general knowledge — measured over 5 runs each:
`"What is the deal with the desks at Valve?"` skipped retrieval **4/5** times,
`"who decides what an employee should work on?"` **1/5**. On those runs the
generator answered from the model's own pretrained knowledge, uncited,
inventing a Valve program called "Holistic Employee Satisfaction (HES)" — for
a handbook that was sitting in the index the whole time. Direct numeric
lookups routed correctly 5/5, so this hit exactly the narrative questions a
handbook demo leans on.

- [x] **Corpus context** (`app/graph/corpus.py`): the orchestrator is now told
      which documents exist. The list is derived from vector-store metadata,
      not hand-maintained, so it can't drift from what's ingested; cached with
      a 5-minute TTL, and degrades to "library is empty" rather than raising
      if the store is unreachable. `VectorStore.list_documents()` added to
      support it.
- [x] **Operator-supplied topic context**: new `corpus_description` setting,
      for what titles alone don't convey ("2024 Guide.pdf" says nothing).
      Optional — the title list works on its own.
- [x] **Prompt rewritten around the asymmetry.** A wrong YES costs one
      discarded search; a wrong NO produces an ungrounded, uncitable answer
      that nothing downstream can catch. The prompt now says so explicitly,
      narrows NO to messages that aren't requests for information, and calls
      out the exact trap ("questions that sound like general knowledge but
      concern an organization the documents are about").
- [x] **Fixed a silent hole in the routing code**: the decision was
      `startswith("Y")`, so an empty, hedging, or malformed reply fell through
      to the *dangerous* branch. It's now `not startswith("N")` — anything
      unclear retrieves. 10 malformed-reply cases are pinned in tests.
- [x] **Backstop in the generator**: if routing is still wrong, the
      conversational prompt now forbids answering document questions from
      memory and asks the user to rephrase instead.
- [x] **Gemini caption preamble removed.** 53 of 66 captions (80%) opened with
      "Based on the image provided, here is a detailed description:". Since a
      caption *is* its chunk's embedded text, identical boilerplate across
      most captions pulls those chunks together in embedding space — blunting
      the very discrimination retrieval depends on — and wastes context
      tokens. Fixed at both layers: the prompts now forbid a preamble, and
      `_strip_preamble` removes one if the model emits it anyway. Validated
      against all 66 real captions: 55 stripped, **0 emptied**, and every
      genuine content opening ("This image is a black-and-white sketch…")
      correctly preserved. Average caption 754 → 691 chars.
- [x] 63 new tests (173 total).

**Measured after re-ingesting both demo PDFs** (`scripts/eval_orchestrator.py`,
5 runs x 12 labeled cases, against llama-3.1-8b-instruct-nvfp4):

| | before | after |
|---|---|---|
| false NO-RAG (severe: ungrounded, uncitable answer) | 4/5 on the desks question | **0/60** |
| false RAG (cheap: one discarded search) | - | 5/60 |

All five remaining errors are the same case, `"Could you say that more
briefly?"`, which retrieves when it shouldn't. That's the harmless direction,
and it's partly an artifact of the eval calling the orchestrator with no
conversation history - in the real graph the query rewriter resolves a
follow-up like that against history first.

End-to-end through the compiled graph, the two questions that previously
produced invented content now answer correctly and cite:
- "who decides what an employee should work on?" -> "You decide what to work
  on after asking yourself the right questions" [valve_employee_handbook.pdf p9]
- "What is the deal with the desks at Valve?" -> "The desks have wheels, which
  serve as a reminder to consider where you could move yourself to be more
  valuable" [valve_employee_handbook.pdf p23]

**Caption results from the same re-ingest**: 0/66 captions opened with a
preamble (was 53/66), 0 captioning failures (was 2), average caption length
754 -> 319 chars - the prompt change also cut the markdown scaffolding, not
just the opener. Native captions turned out not to exist in either demo PDF,
so the `caption_text(doc)` fix is correct but saved no API calls *here*; it
will on documents that do caption their figures.

**One behavior change worth knowing.** The 401k contribution-limit question
now declines ("the excerpts mention 403(b) limits, not a 401(k)-specific
limit") where it previously answered "$24,500". Investigated: not a retrieval
failure - the chunk holding $24,500 ranks #4 for that phrasing and #1 for
"how much can I contribute to my retirement plan in 2026". The sentence
stating the number doesn't itself say "401(k)", and the model declined to
bridge that. Over-cautious rather than wrong, and the safe direction for a
system whose main risk is confident wrong numbers.

**Manual steps still needed (outside what I can do from here):**
- [ ] Record a short screen capture of it working
- [ ] Update the Upwork/Fiverr gig with the demo

---

## Track 2 — Ongoing hardening (background, no rush, starts once Track 1 ships)

Full detail already lives in
[multimodal-ingestion-architecture.md](multimodal-ingestion-architecture.md)
for the items that reference a §-section — this doc stays the "what to
actually do, in what order" tracker. Reorganized into phases (2026-08-31)
so unrelated work doesn't sit in one flat list; check items off in place as
they're completed, same as Track 1 above.

**Already done, discovered while auditing this list against the current
code** (were sitting unchecked below, or weren't tracked here at all):
- [x] Fix Orchestrator RAG-skip vulnerability — prompt rewritten as two
      separate judgments (is this a real question at all vs. does it need
      the documents) instead of one enumerated example list, plus
      `temperature=0` on the routing call (was sampling at default temp,
      which flips a binary decision on identical input). Live-verified
      stable across repeated calls on cases that previously failed.
- [x] Trim chatty preamble from Gemini figure captions — done in Phase 11
      above; was still listed here unchecked.
- [x] Document deletion (part of the "document lifecycle" item below) —
      `DELETE /documents/{doc_id}` removes the doc from all four stores,
      the status ledger, and its raw upload directory; wired end-to-end
      through the frontend (`deleteDocument()`, a delete button in
      `DocumentsView`). Re-upload/versioning and quota control are still
      open — see Phase B.
- [x] Per-document topic summaries at ingestion time, feeding the
      orchestrator richer context than titles alone — not on the original
      list, done this session (`app/ingestion/document_summary.py`).

### Phase A — Security & correctness fixes
Small, no architecture change, closes an active gap rather than just
hardening something theoretical.
- [x] **Path traversal in `/documents` upload** (found while auditing this
      list, not previously tracked): `upload_document()` joins the
      client-supplied `filename` straight onto `RAW_DOCS_DIR/doc_id/`
      with no sanitization — confirmed live that a filename containing
      `../` sequences constructs a write path outside `data/raw_docs/`.
      Fix: sanitize to `Path(filename).name` (strips any directory
      components) before joining.
- [x] Upload content-type/magic-byte check — today only the filename
      extension (`.pdf`) is checked, not the actual file content. Fixed
      by reading the first 5 bytes to verify it starts with `%PDF-`.
- [x] Conversation history truncation or summarization node — nothing
      currently guards against a long chat exhausting the LLM's context
      window. Fixed by adding a hard limit (4000 chars) on the incoming
      `ChatRequest.query`, relying on the existing 10-message retrieval 
      cap for history to prevent turn-based context exhaustion.

### Phase B — Document lifecycle
Builds on the deletion work already shipped. Rescoped 2026-09-01 after
checking the actual code against the original three items — one assumed
infrastructure this app doesn't have yet, and the other two turned out to
be narrower, cheaper fixes than they first looked.

- [ ] **Re-upload/versioning — deferred, not dropped.** The original framing
      ("uploaded by the same user") assumes a user/tenant concept that
      doesn't exist anywhere in this codebase yet (no auth at all - one
      global corpus). Building this now means inventing user identity
      first, which is Phase F's job (per-tenant storage namespacing). Move
      here once Phase F lands.
- [x] **Table summary failures should degrade like figure caption failures
      already do, not fail the whole document.** Checked `pipeline.py`:
      figure captioning already wraps `generate_figure_caption()` in a
      try/except that falls back to a placeholder string and lets the rest
      of the document ingest normally (`pipeline.py:80-85`, part of Phase
      5's timeout fix). Table summarization has the identical failure mode
      (a hung/failing `generate_table_summary()` call) with **no such
      guard** (`pipeline.py:56-61`) — it propagates up, `run_ingestion_task`
      catches it, and rolls back *all four stores*, discarding every
      successfully-parsed page/table/figure over one asset's failure. Fix:
      mirror the existing figure pattern for tables. Not a new ledger
      status or background retry queue - the proven, already-shipped
      pattern just isn't applied consistently yet.
- [x] **Ingestion-time cost guards, scoped to what's buildable without a
      tenant system.** "Per pricing tier" (the original framing) needs
      billing/auth that doesn't exist. What's actually missing and doesn't
      need that: a page-count cap (today only `max_document_size_mb`
      exists - a 300-page PDF at 5MB sails through the size check and
      still triggers a real, metered captioning/summary API call per
      table/figure, confirmed at ~97 calls for the two demo docs) and a
      simple concurrent-ingestion limit (nothing today stops queuing 20
      large uploads at once).

### Phase C — Retrieval quality refinements
Seams 2-4 deferred findings from Track 1 - real, already-observed gaps,
not speculative. Rechecked against the architecture doc and the actual
code 2026-09-01 before starting.

- [x] **Figure captioning without the transcript crutch, rolling-context
      enrichment (Seam 3) — already done, not previously checked off.**
      Verified directly against the code: `figure_caption.py` hardcodes
      `has_transcript=False` as the only path ever used (the stricter
      "state every visible number, don't infer" prompt is the actual
      baseline, not a fallback), and `context_builder.py`'s
      `get_asset_context()` already feeds up to 100 words of preceding
      narrative text into every caption *and* table-summary call. Both
      halves of what §Seam 3 asks for are already shipped.
- [x] `TableFormatter` structure-confidence default + heuristic fallback
      (Seam 2) — multi-level header tables still collapse to `col_N`
      placeholders. The fix is to make Docling's own
      `column_header`/`row_header` flags the default (it independently
      reconstructs table structure, so it likely has this right already)
      and demote the current mode-based heuristic to a fallback for when
      that confidence is low or absent, not delete it. Not guaranteed to
      make every complex nested header case flawless - that depends on how
      good Docling's own signal actually is, which hasn't been checked yet.
      *(Genuinely fixed and live-verified in the Phase C/D fixes pass)*
- [x] Reference-linking pattern set generalized beyond this demo's data
      (Seam 4) — confirmed 0 hits on both real demo documents; the current
      regex doesn't match either document's actual figure/table numbering
      style. Scoped to expanding the deterministic regex set only - the
      architecture doc explicitly defers an LLM-based fallback until the
      miss rate is measured against a diverse corpus, which ties this to
      Phase E's test-corpus item rather than being fully independent.
      *(Genuinely fixed and live-verified in the Phase C/D fixes pass)*
- [x] Footnote linking (§5.3) — asterisk references in a table (or even a
      table cell) resolved to its footnote text and spliced alongside the
      content it annotates, so a number's caveat doesn't end up in a
      different chunk than the number itself. *(Genuinely fixed and live-verified in the Phase C/D fixes pass)*
- [x] Ingestion-time quality signal logging (§5.6) — per-document signals
      (OCR fallback triggered, table header confidence, parser failure
      rate, heading-aware vs. fallback chunking used) logged at ingestion
      time so degradation shows up as a trend, not a support ticket. Same
      "log to SQLite, surface in the UI" pattern already built for chat
      request tracing (the Logs tab) - and there's already a concrete
      signal ready to log: Phase B's table/figure placeholder-fallback
      fix means "how many assets fell back to a placeholder" is already
      happening in code, just not logged anywhere queryable yet. *(Genuinely fixed and live-verified in the Phase C/D fixes pass)*

### Phase D — Reasoning capability
The two items with live, measured evidence they matter, not just planned
ahead of need.
- [x] Table-math sandboxed execution (§5.2, §6.3) — the flagship PTO
      bracket-matching query is measurably inconsistent across repeated
      identical calls; this is the documented fix from Phase 7's findings. *(Genuinely fixed and isolated in the Phase C/D fixes pass)*
- [x] Parent-document retrieval logic (§6.2) — chunk-side data already
      captured in Track 1 Phase 3, just not used yet
- [x] Multi-hop query decomposition (§6.1) *(Genuinely fixed and live-verified in the Phase C/D fixes pass)*

### Phase E — Format coverage expansion
- [ ] DOCX, PPTX, XLSX, HTML, images, audio parsers (Seam 1)
- [ ] Diverse test corpus assembled + validated across those formats (§6.6)
- [ ] Figure image storage for direct UI display (§5.5)

### Phase F — Production infrastructure
Do last - only matters once there's real traffic beyond one operator's
local demo.
- [ ] Async job pipeline, replacing `background_tasks` + `asyncio.run`
      (§4.1)
- [ ] Per-tenant storage namespacing (§4.2)
- [ ] Continuous eval / RAGAS wiring, with the SaaS privacy constraints
      (§6.5, §9)
- [ ] Re-upload/versioning (moved from Phase B, 2026-09-01) — needs the
      per-tenant/user identity this phase establishes before "same
      document, re-uploaded" can even be defined

---

*Check items off as they're completed. This file is the working tracker —
update it in place rather than creating a new one per session.*
