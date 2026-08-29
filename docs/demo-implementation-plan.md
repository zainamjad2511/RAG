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
      added beyond the original `ParsedFiling` shape specifically to carry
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
      in the benefits guide, **57** in the Valve handbook (SEC HTML had
      zero; this is the first real evidence the heading-aware default is
      viable, not just theoretically possible)
- [x] Added `SectionHeaderItem` detection to `DoclingPdfParser` (must be
      checked before the generic `TextItem` branch, since
      `SectionHeaderItem` is a subclass of it — confirmed empirically)
- [x] Added `is_heading` to `TextBlock`
- [x] Implemented `chunk_document()` in `chunker.py` — extends the existing
      asset-boundary logic (same one-asset-per-chunk rule, same
      `ASSET_CONTEXT_WORDS` cap) with a forced boundary at every heading
      transition; overlap never carries across a section boundary
- [x] Deliberately did **not** hand this to Docling's own `HybridChunker` —
      that was tested and rejected earlier in this project for a reason
      independent of heading signal (it fragments every table into
      per-row sub-chunks); building on our own proven table-safe logic was
      the right call even now that headings exist
- [x] `chunk_text_with_assets` (flat string, no headings) kept as-is for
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
- [x] Added `page_no` tracking to `chunk_document()` — the page a chunk's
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
- [x] Found and fixed three stale SEC-specific spots while touching this
      code — necessary for the demo to make sense, not scope creep: the
      generator's system prompts ("SEC filings" → "uploaded documents"),
      the fallback message ("in the filings" → "in the documents"), and
      `chat.py`'s `Source` model (`ticker`/`form`/`chunk_index` →
      `source_filename`/`doc_title`/`page_no`)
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
      narrative questions, one negative control (stock ticker — neither
      document covers this)
- [x] Found and fixed a real bug during the first run: the evaluator judged
      the correct PTO table "insufficient" because the question asked about
      "3 years" while the table only has tenure *brackets* ("more than 1 but
      fewer than 5 years") — the small model wasn't connecting the two.
      Fixed by clarifying `evaluator.py`'s system prompt to explicitly cover
      bracket/range matching. Re-verified the negative control (Q6) still
      correctly declines after the fix — the fix didn't make the evaluator
      falsely permissive.
- [x] Also found and fixed three remaining stale SEC-specific prompts while
      testing the full pipeline (`orchestrator.py`'s system prompt was the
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
- [x] Ensure the downstream ingestion/chunking pipeline dynamically injects these AI-generated captions alongside the `[TABLE:id]` and `[FIGURE:id]` placeholders within the `text_blocks` before final chunking.

**Manual steps still needed (outside what I can do from here):**
- [ ] Record a short screen capture of it working
- [ ] Update the Upwork/Fiverr gig with the demo

---

## Track 2 — Ongoing hardening (background, no rush, starts once Track 1 ships)

Full detail already lives in
[multimodal-ingestion-architecture.md](multimodal-ingestion-architecture.md)
— this is just the checkbox view for tracking, pointing back to the
relevant section.

- [ ] Format coverage beyond PDF: DOCX, PPTX, XLSX, HTML, images, audio (Seam 1)
- [ ] Diverse test corpus assembled + validated (§6.6)
- [ ] `TableFormatter` structure-confidence default + heuristic fallback (Seam 2)
- [ ] Figure captioning without transcript crutch, rolling-context enrichment (Seam 3)
- [ ] Reference-linking pattern set generalized beyond this demo's data (Seam 4)
- [ ] Footnote linking (§5.3)
- [ ] Structured table storage for future table-math sandboxing (§5.2, §6.3)
- [ ] Figure image storage for direct UI display (§5.5)
- [ ] Ingestion-time quality signal logging (§5.6)
- [ ] Async job pipeline, replacing the demo's simple script (§4.1)
- [ ] Per-tenant storage namespacing (§4.2)
- [ ] Upload security hardening (§4.4)
- [ ] Document lifecycle: re-upload/versioning, deletion propagation, partial
      success handling, ingestion-time quota/abuse control (§8)
- [ ] Parent-document retrieval logic (chunk-side data already captured in
      Track 1 Phase 3) (§6.2)
- [ ] Multi-hop query decomposition (§6.1)
- [ ] Table-math sandboxed execution (§6.3)
- [ ] Continuous eval / RAGAS wiring, with the SaaS privacy constraints (§6.5, §9)

---

*Check items off as they're completed. This file is the working tracker —
update it in place rather than creating a new one per session.*
