# PDF citation navigation — implementation checklist

Clicking a citation chip opens the source PDF in an in-app modal, scrolled
to the cited page, so an answer can be verified against the original
document. Scope decided 2026-09-13: page-level jump only — bbox/line-level
highlighting inside the page is explicitly out of scope for v1 (only
worth adding later for tables/figures, where the parser already computes
a bbox; not for plain text, where it doesn't).

## Why this needs backend changes first

Checked before writing this plan: the raw uploaded PDF is deleted
unconditionally after ingestion (`run_ingestion_task`'s `finally` block,
`app/api/documents.py`) — no store (vector/table/figure/keyword) retains
the original file. There is also no static-file-serving endpoint anywhere
in `app/main.py` today, and no `doc_id` field in the citation payload that
reaches the frontend (`app/api/chat.py`'s `done` event only sends
`source_filename`, `doc_title`, `page_no`). All three gaps have to close
before the frontend can do anything.

Native browser PDF viewers already jump to a page via a URL fragment
(`file.pdf#page=N`), so no PDF-rendering library (`react-pdf`,
`pdfjs-dist`) or bbox math is needed for this scope — an `<iframe>` in a
modal is enough.

## Storage design: a provider abstraction, not a filesystem call inline

Decided 2026-09-13: raw PDF storage goes through a `RawDocumentStore`
interface, following the exact pattern every other storage concern in
this app already uses (`app/providers/{vectorstore,keyword,tablestore,
figurestore,logstore,llm,embeddings,reranker,vision,documentparser}/` —
each an ABC in `base.py` + concrete implementation(s) + a `get_xxx()`
factory in `config.py` picked by a settings enum). Writing Phase 1 as a
direct filesystem call inside `documents.py` would be the one storage
concern in this codebase that doesn't follow that shape — worth avoiding
now rather than retrofitting later, especially since a cloud move
(S3) is already planned (see Phase 9).

The interface is shaped around streaming + an optional signed-URL escape
hatch, not a local path — a local path is an assumption that breaks the
moment the backend is S3:

```python
class RawDocumentStore(ABC):
    @abstractmethod
    async def save(self, doc_id: str, source_path: Path) -> None: ...

    @abstractmethod
    async def exists(self, doc_id: str) -> bool: ...

    @abstractmethod
    def open_stream(self, doc_id: str) -> AsyncIterator[bytes]: ...

    @abstractmethod
    async def delete(self, doc_id: str) -> None: ...

    async def presigned_url(self, doc_id: str, expires_in: int = 300) -> str | None:
        """None means 'no such thing for this backend' - caller falls back
        to open_stream() and proxies bytes itself. A local disk store has
        no meaningful signed URL; an S3-backed one does, and should be
        preferred (browser fetches directly from S3, backend never
        touches the bytes)."""
        return None
```

`GET /documents/{doc_id}/file` is written against this interface from the
start: if `presigned_url()` returns something, `307` redirect to it;
otherwise `StreamingResponse(store.open_stream(doc_id), media_type="application/pdf")`.
Written this way, the endpoint never needs to change when the backend is
swapped later (Phase 9) — that's the actual Liskov/dependency-inversion
payoff, not just following convention for its own sake.

## Phase 1 — `RawDocumentStore` interface + local implementation (backend)
- [x] `app/providers/rawdocstore/base.py` — `RawDocumentStore` ABC as
      above
- [x] `app/providers/rawdocstore/local_store.py` — `LocalRawDocumentStore`:
      `save`/`delete` are plain filesystem ops against
      `data/documents/{doc_id}/source.pdf`; `open_stream` reads the file
      in chunks; `presigned_url` uses the inherited default (`None`)
- [x] `config.py`: `raw_document_store_provider` setting (enum, default
      `local`) + `get_raw_document_store() -> RawDocumentStore` factory,
      matching the existing `get_vector_store()`/`get_table_store()`
      pattern exactly
- [x] In `run_ingestion_task`'s `try` block, after
      `ledger.set_status(doc_id, filename, "ready")` succeeds, call
      `await get_raw_document_store().save(doc_id, file_path)` (replaces
      the direct `shutil.move` this plan originally sketched)
- [x] Leave the existing `finally` cleanup of `data/raw_docs/{doc_id}/`
      unchanged — it's a no-op on success (already saved out via the
      store) and still deletes properly on failure (nothing saved)
- [x] Update `delete_document` to also call
      `await get_raw_document_store().delete(doc_id)`, not just clean up
      the `raw_docs` staging copy it already handles

## Phase 2 — Serve the stored PDF (backend)
- [x] Add `GET /documents/{doc_id}/file` in `app/api/documents.py`,
      written against `RawDocumentStore` as described above (signed-URL
      redirect when available, streamed bytes otherwise)
- [x] 404 when `store.exists(doc_id)` is `False` (covers documents
      ingested before this change)
- [x] For the local store's streamed-bytes path: confirm chunked
      `StreamingResponse` is enough for the browser's native viewer to
      page through a large PDF (no HTTP Range support needed for v1 —
      that's a `FileResponse`-only feature and only matters if a later
      local-store optimization swaps to it; not required for this scope)

## Phase 3 — Thread `doc_id` through the citation chain (backend)
- [x] `app/graph/context.py`, `build_context()`: add
      `"doc_id": chunk.metadata.get("doc_id")` to each `sources.append({...})`
- [x] `app/api/chat.py`: add `"doc_id": c.get("doc_id")` to the citation
      dict built just before the `done` SSE payload
- [x] No change needed in `generator.py`'s `_resolve_citations` — it
      already passes source dicts through unchanged

## Phase 4 — Backend tests
- [x] `tests/test_rawdocstore.py` (new): `LocalRawDocumentStore` —
      save/exists/open_stream/delete round-trip against a temp dir, plus
      move-not-copy, no-collision-between-docs, delete-of-unknown-id, and
      `presigned_url() is None` for the local backend
- [x] `tests/test_documents_api.py`: `GET /documents/{doc_id}/file` —
      404 when `store.exists()` is `False`, 200 + correct bytes/
      content-type when it exists, redirect when `presigned_url()` is set
      (mocking `get_raw_document_store`, same style as the existing
      `mock_vector_store`/`mock_all_stores` fixtures)
- [x] Confirmed the new `store.save()` call on success doesn't break
      `test_a_successful_ingestion_does_not_touch_any_store_directly` (it
      already excludes the `"raw"` fixture key) — and added two more:
      `test_a_successful_ingestion_persists_the_raw_document` (asserts
      `save()` is actually called) and
      `test_a_raw_document_save_failure_does_not_roll_back_the_other_stores`
      / `..._still_marks_the_ledger_ready` (the exception-scope bug found
      during Phase 1 verification stays fixed)
- [x] Updated `tests/test_context.py`'s citation-shape test
      (`test_sources_carry_the_citation_fields`) to expect `doc_id`, and
      added `test_chat_streaming_citations_carry_doc_id` to
      `tests/test_chat_api.py` — the one gap flagged during Phase 3
      verification (no test previously exercised a non-null `doc_id`
      through the SSE `done` payload)
- [x] `pytest -q` full suite green — 248 passed (11 new)

## Phase 5 — Frontend types & API helpers
- [x] `frontend/lib/types.ts`: add a real `Citation` interface —
      `{ doc_id: string; doc: string; page: number }` (none exists there
      today; `CitationChip.tsx` currently defines its own narrower local
      shape with no `doc_id`)
- [x] `frontend/lib/api.ts`: add
      `documentFileUrl(docId: string, page?: number)` helper, guarding
      the `page_no` unknown sentinel (`-1`/`null` → omit the `#page=`
      fragment)
- [x] `frontend/hooks/useChatStream.ts`: `citationsWithNum` mapping in
      the `done` handler also carries `doc_id: c.doc_id`

## Phase 6 — PDF modal component (frontend, new)
- [x] `frontend/components/PdfViewerModal.tsx` — props
      `{ docId: string; page: number; onClose: () => void }`
- [x] Overlay + panel, close button, escape-key / backdrop-click to close
      (match whatever modal pattern already exists elsewhere in the app,
      if any — check first rather than inventing a second pattern)
- [x] `<iframe src={documentFileUrl(docId, page)} />` filling the panel

## Phase 7 — Wire up `CitationChip`
- [x] `frontend/components/CitationChip.tsx`: update prop shape to
      `{ n: number; doc_id: string; doc: string; page: number }`
- [x] Change from `<span>` to a `<button>` with `onClick` opening the modal
- [x] Degrade gracefully when `doc_id` is missing/falsy (legacy citation
      from before this feature, or a doc ingested before Phase 1) — render
      as plain non-clickable text, same pattern `RequestsView` already
      uses for null `request_id` rows
- [x] `frontend/app/globals.css`: modal overlay/panel styles using
      existing tokens (`var(--surface)`, `var(--border)`,
      `var(--radius-*)`), plus a clickable-state style for `.citation-chip`

## Phase 8 — Verification
- [ ] Upload a fresh PDF, confirm `data/documents/{doc_id}/source.pdf`
      exists after ingestion completes and `data/raw_docs/{doc_id}/` is gone
- [ ] Ask a question that produces a citation; confirm the SSE `done`
      payload's citations include a real `doc_id`
- [ ] Click a citation chip — modal opens, iframe loads the PDF, lands on
      the correct page (test a citation from page > 1, not just page 1)
- [ ] Confirm a *failed* ingestion still deletes the raw upload, and
      `DELETE /documents/{doc_id}` removes `data/documents/{doc_id}/` too
- [ ] Citation from a document ingested before this change — chip
      degrades to non-clickable, doesn't 404 the whole page
- [ ] `pytest -q` and `npx tsc --noEmit` both clean

## Phase 9 — Cloud-ready storage backend (S3 / MinIO) — follow-on, not required for v1
Not needed for the citation feature itself (`LocalRawDocumentStore`
covers that completely) — this is about proving the abstraction from
Phase 1 actually pays off before there's a real cloud migration forcing
the issue.
- [ ] `docker-compose.yml` (new to this repo) — a MinIO service exposing
      an S3-compatible API on localhost, for cost-free local dev/test
      parity with real AWS S3
- [ ] `app/providers/rawdocstore/s3_store.py` — `S3RawDocumentStore` using
      `boto3`; `save`/`open_stream`/`delete`/`exists` against a bucket;
      `presigned_url` implemented for real (via
      `generate_presigned_url`), unlike the local store's `None` default
- [ ] Config: `AWS_ENDPOINT_URL` (set for MinIO in dev, unset for real
      AWS in prod — `boto3`'s S3 client accepts a custom endpoint, so the
      same `S3RawDocumentStore` code works against both with zero code
      changes), plus bucket name / credentials settings
- [ ] `raw_document_store_provider` setting gains an `s3` option in the
      enum, wired into `get_raw_document_store()` alongside `local`
- [ ] Verify against MinIO: upload a doc, confirm it lands in the bucket,
      confirm `GET /documents/{doc_id}/file` 307-redirects to a working
      presigned URL instead of streaming bytes through the backend
- [ ] Verify `/documents/{doc_id}/file`'s endpoint code needed zero
      changes to support this — that's the actual test of whether Phase 1's
      abstraction was worth doing

## Phase 10 — Persist citations across reloads (backend + frontend)

Real bug found during Phase 8 verification, not a planned nice-to-have:
`GET /sessions/{id}` only ever returns `role`/`content` (see `messages`
schema in `sqlite_store.py`) — citations were never persisted anywhere.
`app/page.tsx`'s `handleChatSubmit` refetches session history right after
every completed turn ("lock it in... exact parity with the backend
representation") and replaces `activeMessages` with it, which was
silently wiping out every citation within moments of it appearing — live
turn or not. A frontend-only patch (already shipped, 2026-09-15:
`onDone` now hands citations back directly and `page.tsx` re-attaches
them to the just-finished message) fixes this for the current tab only —
a real page reload, or clicking away to another session and back, still
loses them, because they were never actually saved. This phase fixes it
at the root.

### `app/providers/logstore/sqlite_store.py`
- [x] `SCHEMA`: add `citations_json TEXT` to the `messages` table (new
      installs get it from the start)
- [x] Guarded migration for existing databases, same pattern as the
      existing `request_logs.request_id` one:
      `ALTER TABLE messages ADD COLUMN citations_json TEXT` wrapped in
      `try/except sqlite3.OperationalError`
- [x] `add_message()`: new `citations: list[dict] | None = None` param,
      `json.dumps(citations) if citations else None` into the new column
- [x] `get_history()`: select the new column too, `json.loads(...)` when
      not null, include as `Message`'s `citations` field. Deliberately
      not a separate `get_display_history()` method — `Message` is a
      dict-style `TypedDict` and both existing consumers
      (`query_rewriter.py`/`generator.py`'s `f"{m['role']}: {m['content']}"`
      history-text building) only read `role`/`content`, so an unused
      extra key costs them nothing; not worth a second method + ABC
      surface for that

### `app/graph/state.py`
- [x] `Message` TypedDict: add `citations: list[dict] | None` field

### `app/providers/logstore/base.py`
- [x] `LogStore.add_message()` abstract signature: add the same
      `citations: list[dict] | None = None` param

### `app/api/chat.py`
- [x] Move the existing `citations = [...]` list-comprehension (currently
      built just before `done_payload`) to run *before* the
      `log_store.add_message(session_id, "assistant", answer)` call, and
      pass `citations=citations` into that call — reusing the same list
      for both persistence and the SSE payload rather than building it twice

### `app/api/sessions.py`
- [x] `MessageOut` Pydantic model: add `citations: list[dict] | None = None`
- [x] `get_session()`: include `"citations": m.get("citations")` in the
      returned dicts

### Backend tests
- [x] `sqlite_store` round-trip: `add_message(..., citations=[...])` then
      `get_history()` returns them back intact
- [x] Migration idempotency: `ALTER TABLE messages ADD COLUMN` doesn't
      crash against a pre-existing (pre-migration) database on second
      startup — same shape as the existing `request_logs` migration test.
- [x] `GET /sessions/{id}` test asserting a message's `citations` field
      round-trips through the API

### Frontend
- [x] `lib/types.ts`: `MessageOut` gains `citations?: RawCitation[] | null`
      (the backend's raw shape — `source_filename`/`doc_title`/`page_no`/
      `doc_id` — distinct from the display shape `{n, doc, page, doc_id}`
      `DisplayMessage`/`StreamMessage` already use)
- [x] Extract the citation-shape mapping already duplicated inline in
      `useChatStream.ts`'s `done` handler into a shared helper (e.g.
      `lib/citations.ts`), so both the live SSE path and history loaded
      from `GET /sessions/{id}` map raw backend citations to display
      shape the same way instead of drifting
- [x] `app/page.tsx`: every `getSessionMessages(...)` call site (mount
      restore, session switch, post-turn refetch) runs messages through
      that mapper before `setActiveMessages`
- [x] Once this lands, the Phase-8-era "re-attach citations from the live
      turn after refetch" patch in `handleChatSubmit` becomes redundant —
      the refetched `msgs` will already carry correct citations straight
      from the backend. Remove it rather than leave two sources of truth
      that could silently drift apart (e.g. if the live mapping and the
      persisted mapping ever diverge)

### Verification
- [x] Ask a question that produces a citation, confirm the chip appears
      (already working post-patch)
- [x] Reload the page — chip must still be there (the actual regression
      this phase fixes)
- [x] Switch to a different session in the sidebar, then switch back —
      chip still there
- [x] Restart the backend against the existing `data/agentic_rag.db`
      (don't delete it) — confirm no crash, the `ALTER TABLE` migration
      is a no-op on a database that already has the column
- [x] A message sent *before* this migration (no `citations_json` row)
      loads with `citations: null` / no chip — degrades the same way a
      pre-Phase-1 document already does, not an error
- [x] `pytest -q` and `npx tsc --noEmit` both clean

## Phase 11 — Bbox provenance: capture + persist (backend)

Supersedes the old "Deferred" bbox note below. Decided 2026-09-16, after
actually comparing it against client-side text-matching as the way to
locate a citation precisely on its page (the alternative considered and
rejected - see conversation history around this date for the full
reasoning): **bbox, uniformly, for every citation type - no text-search
fallback.** Two things settled that:

- Confirmed live that `chunker.chunk(parsed, embed_text_by_id)`
  (`app/ingestion/pipeline.py:110`) splices each table's LLM-written
  summary and each figure's LLM-written caption directly into the chunk's
  word stream *before* embedding (`embed_text_by_id[table.id] =
  f"{summary} {row_label_text}".strip()`, `pipeline.py:78`/`104`) - so
  `chunk.text` itself, not just `context_piece()`'s later injection, is a
  genuine mix of real PDF words and LLM-authored text for any chunk
  touching a table/figure. Text-matching against the rendered page would
  reliably fail for exactly the citations people most want to verify
  precisely (numbers pulled from tables). A single deterministic
  mechanism beats a hybrid with two different reliability profiles.
- We're in development - no constraint to keep this working against
  already-ingested documents. Re-ingesting to get bbox is fine, which
  removes text-matching's one genuine advantage (works retroactively).

**Sequencing**: this phase assumes Phase 10 (citation persistence) has
already landed. Bbox becomes one more field inside the citation dict
Phase 10 persists to `messages.citations_json` - no second migration,
and no "citations work but their bbox vanishes on reload" gap to worry
about.

**What gets highlighted**: the full bbox extent of the cited chunk's
region(s) on the page - not a sub-chunk sentence, since nothing tracks
finer-than-chunk granularity and the citation itself is chunk-level.

### `app/providers/documentparser/docling_parser.py`
- [ ] Stop discarding `_bbox` for plain text items (currently thrown away
      at the two `_provenance(item)` call sites for section headers and
      body text, around lines 208/215) - `_provenance()` already computes
      it uniformly for every Docling item type, table/figure/text alike
- [ ] `TextBlock` (`app/providers/documentparser/base.py`): add
      `bbox: tuple[float, float, float, float] | None = None`, matching
      the field `ParsedTable`/`ParsedFigure` already have
- [ ] **First real verification task, before anything else in this
      phase**: confirm Docling's bbox coordinate origin empirically
      (top-left vs. bottom-left/PDF-style) against a real parsed page -
      this determines the axis-flip math Phase 12's highlight overlay
      needs, and getting it wrong is the one bug a unit test on raw
      numbers won't catch (only a rendered, eyeballed highlight will) -
      confirm it here anyway with a small script/test asserting bbox
      values against a known element's expected position, cheaper than
      discovering it's wrong after Phase 12's UI is built

### `app/ingestion/chunker.py`
- [ ] `_chunk_record()`: add a `bboxes: list[tuple[float, float, float,
      float]]` field, alongside the existing `table_ids`/`figure_ids` -
      accumulate every contributing `TextBlock`'s bbox as words get
      merged into `current_words`, same lifecycle as `current_table_ids`/
      `current_figure_ids` (reset on `flush()`, appended on each
      consumed block) - a list because one chunk can span several source
      text blocks and occasionally a page boundary (the chunker's own
      existing comment already flags page-straddling as an approximation
      - bboxes make that concrete instead of silently imprecise)
- [ ] `HeadingAwareChunker.chunk()`: thread `bboxes` through the same way
      `page_no` already is

### `app/providers/tablestore/base.py` + `sqlite_store.py`
### `app/providers/figurestore/base.py` + `sqlite_store.py`
- [ ] Add a `bbox` column to `TableRecord`/`FigureRecord` and their
      schemas - the parser already computes `ParsedTable.bbox`/
      `ParsedFigure.bbox`, `pipeline.py` just never reads it
      (`pipeline.py:68-76`/`93-103` only forward `page_no`) - forward
      `bbox` too

### `app/ingestion/pipeline.py`
- [ ] Chunk metadata dict (`pipeline.py:147-156`): add `"bboxes":
      json.dumps(c["bboxes"])` - Chroma metadata values must be scalar,
      so a list needs JSON-encoding same as any other multi-value field
      here would

### `app/graph/context.py`
- [ ] `build_context()`: add `"bbox": chunk.metadata.get("bboxes")` (
      decoded) to each `sources.append({...})` entry, alongside `doc_id`/
      `page_no` - `None`/empty when a chunk predates this phase or bbox
      genuinely wasn't available for some element
- [ ] For `ref_table_id`/`ref_figure_id` citations (a chunk that
      *references* a table/figure without embedding it - see
      `context_piece()`'s docstring), prefer that table/figure's own
      `bbox` over the citing chunk's - it's the more precise, correct
      region to highlight, and it's exactly the case Phase 11 makes
      available by persisting `TableRecord`/`FigureRecord.bbox`

### `app/api/chat.py`
- [ ] Add `"bbox": c.get("bbox")` to the citation dict built before the
      `done` SSE payload (and, once Phase 10 lands, the same dict
      `add_message()` persists) - same pattern as `doc_id` in Phase 3

### Backend tests
- [ ] `docling_parser.py`: a real parsed test PDF's plain text item has a
      non-null, plausible `bbox` (this is also where the coordinate
      origin gets nailed down empirically, per the task above)
- [ ] `chunker.py`: a chunk spanning two source text blocks ends up with
      two entries in `bboxes`, in order
- [ ] `context.py`: `build_context()` test extended (same file/pattern as
      `test_sources_carry_the_citation_fields` from Phase 3) to assert
      `bbox` round-trips into `sources`
- [ ] `pytest -q` full suite green

## Phase 12 — Render the highlight (frontend)

Depends on Phase 11 (bbox data has to exist and reach the citation
payload before there's anything to draw) and Phase 10 (so it survives
reload same as the rest of the citation).

- [ ] Add `pdfjs-dist` (or `react-pdf`, a thin wrapper over it) to
      `frontend/package.json` - replaces the plain `<iframe>` in
      `PdfViewerModal.tsx`, since overlaying anything on top of the
      browser's native PDF viewer isn't possible from the embedding page
      no matter which locating strategy is used
- [ ] `PdfViewerModal.tsx`: render the cited page via `pdfjs-dist` onto a
      canvas, sized/scaled the same way the current `.pdf-iframe` fills
      the panel
- [ ] Convert each `bbox` tuple to on-screen pixel coordinates, scaled to
      the rendered page size, applying whatever axis conversion Phase
      11's coordinate-origin verification determined - draw as an
      absolutely-positioned overlay `<div>` (or an SVG rect) over the
      canvas, one per bbox entry when a chunk's citation has several
- [ ] Graceful fallback when `bbox` is null/empty on a citation (parser
      genuinely couldn't provide one for some element, or a rare edge
      case) - page-level jump only, i.e. today's behavior, not an error
      state
- [ ] Keep the existing availability check (`PdfViewerModal`'s
      GET-then-cancel probe from Phase 8's fix) before attempting to
      render anything - a document with no stored PDF still shows the
      "source PDF isn't available" message, unchanged
- [ ] `npx tsc --noEmit` and `npm run lint` both clean

### Verification
- [ ] Ask a question that cites a table (a numeric/financial question
      against the 10-K works well for this) - confirm the highlight lands
      on the actual table region, not just the right page
- [ ] Ask a question that cites plain narrative text - confirm the
      highlight lands on the actual cited paragraph
- [ ] A citation whose chunk spans two text blocks - confirm both
      regions get highlighted, not just one
- [ ] Re-ingest a document, confirm bbox survives a full ingest →
      retrieve → cite → highlight round trip end to end
- [ ] `pytest -q` and `npx tsc --noEmit` both clean

## Deferred / explicitly out of scope
- Backfilling PDFs for already-ingested documents - not possible, the
  original file is gone; only newly-uploaded documents benefit
- Client-side text-matching as a highlight-location strategy - considered
  and rejected in favor of uniform bbox (see Phase 11's rationale) -
  worth remembering *why*, not just that it was rejected, if this ever
  comes up again

---

*Check items off as they're completed. Update in place rather than
creating a new file per session.*
