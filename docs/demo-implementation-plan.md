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

### Phase 0 — Demo source data
- [ ] Fetch Basecamp's public employee handbook, assembled as one or more PDFs
- [ ] Find/prepare a realistic benefits-guide-style PDF with real tables
      (PTO accrual by tenure, insurance plan comparison, 401k match tiers)
- [ ] Store both under a demo data directory (e.g. `data/demo_docs/`)
- [ ] Sanity check: both are real text-layer PDFs, not scanned images, not corrupted

### Phase 1 — Seam 1: `DocumentParser` (PDF-only scope)
- [ ] Define the `DocumentParser` ABC: raw file → `ParsedDocument {text, tables, figures}`
- [ ] Rename `ParsedFiling` → `ParsedDocument` (generic naming, matches the
      architecture doc's Seam 1 design)
- [ ] Implement `DoclingPdfParser` — Docling-backed, PDF format only for now
- [ ] Carry Docling's `prov` data (page number, bbox) through into each
      parsed item — this is what Section 5.1 depends on; don't discard it
      this time
- [ ] Minimal failure handling: corrupted file, no-text-layer/scanned PDF
      (detect and report clearly — full OCR fallback can wait for Track 2),
      an oversized-file guard
- [ ] Factory function (`get_document_parser(format)`) — even with one
      implementation today, keep the seam shape so Track 2 slots in cleanly
- [ ] Manual check: parse both demo PDFs, print item counts (tables/figures/
      text blocks) and confirm they look sane

### Phase 2 — Seam 2: `TableFormatter` (reuse, verify against real PDFs)
- [ ] Wire `table_handler.py`'s `table_to_markdown`/`extract_row_labels`
      against the new `ParsedDocument`'s table items
- [ ] Verify specifically against the benefits-guide PDF's tables — these
      are real PDF tables (not the messy SEC HTML this code was originally
      tuned against), so this is the first real test of whether the
      existing heuristic generalizes or needs the "trust Docling's own
      header flags first" refinement from the architecture doc's Seam 2
- [ ] If it needs the refinement to produce correct output, do it now — if
      it already works, note that and defer the refinement to Track 2

### Phase 3 — Seam 5: Chunking (heading-aware default)
- [ ] Check whether Docling actually extracts real `SectionHeaderItem`s
      from these PDFs (this is the first real chance to confirm the
      heading-aware default is viable — SEC HTML never had this signal)
- [ ] If heading signal exists: implement/wire a heading-aware chunking
      strategy
- [ ] Keep `chunk_text_with_assets` (word-window + forced boundary) as the
      fallback for any stretch without heading signal
- [ ] Add `parent_section_id` to chunk metadata (Section 5.4 / 6.2) — even
      though parent-document retrieval logic itself is Track 2, capture the
      data now while chunking is being built, not later
- [ ] Manual check: inspect a sample of chunks, confirm sane boundaries and
      sizes

### Phase 4 — Provenance & citation metadata
- [ ] Carry source filename + page number into chunk metadata (Section 5.1)
- [ ] Reuse `reference_linker.py` for table/figure reference detection —
      check whether its patterns hit anything in this data at all (the
      handbook likely references policies by name, not "Table N" — expect
      low/no hits here, that's fine, just confirm nothing breaks)
- [ ] Manual check: confirm chunk metadata is fully populated as expected

### Phase 5 — Embed + store
- [ ] Reuse existing embedding provider, vector store, keyword store, table
      store as-is (no changes expected here)
- [ ] Write a simple ingestion driver for the two demo docs — a script is
      fine for demo scope, the full async job pipeline is Track 2
- [ ] Use deterministic chunk IDs + upsert (Section 8.3's idempotency
      requirement) even in this simple script, so re-running during
      development is always safe
- [ ] Run ingestion end to end, verify chunk counts, spot-check a few
      chunks' content directly

### Phase 6 — Citation surfacing at generation time
- [ ] Extend the generator to return which chunk(s)/source(s) it used
      (structured — chunk IDs or `{doc, page}` pairs — not freeform citation
      text, per Section 6.4)
- [ ] Resolve those IDs back to displayable "Source: filename, page N" text
      in whatever surfaces the demo (existing `frontend/` if it's ready to
      use, otherwise plain API/CLI output is fine for a first demo)

### Phase 7 — Demo script & validation
- [ ] Write 5-6 test questions spanning both documents, including the
      flagship numeric+citation query ("how many PTO days do I get after 3
      years?")
- [ ] Run every question, verify correctness, verify the citation is
      accurate, verify nothing is hallucinated
- [ ] Fix whatever breaks — expect real bugs here, same as every prior
      phase of this project; that's the point of testing against real data
      before calling it done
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
