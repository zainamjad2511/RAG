# Application rebuild: streaming-first architecture

## Context

Starting over, by explicit request: discard the earlier incremental plan's
backend endpoint shape and frontend design, and design the full
application - backend and frontend - as one coherent system, built around
real token streaming rather than wait-then-show.

This is not a guess about whether streaming is worth it. Two things were
verified live against your actual deployed model before designing anything
around them:

**1. The self-hosted model genuinely streams token-by-token**, not a
buffered dump disguised as SSE. Measured directly against
`OPENAI_BASE_URL` (`llama-3.1-8b-instruct-nvfp4`):
```
time to first token: 1.7s
39 tokens over 1.9s total, inter-token gaps mostly 0.2-5ms
```
That first-token latency (~1.7s) is exactly the wait a spinner currently
hides completely; streaming turns it into "the answer is already
appearing."

**2. LangGraph (already a dependency, already how this app's agentic loop
is built) has a built-in mechanism for exactly this**, confirmed against
the installed version rather than assumed from memory:
- `langgraph.config.get_stream_writer()` - callable from inside any node,
  pushes arbitrary data into the graph's stream in real time.
- `graph.astream(state, stream_mode=["custom", "updates"])` - consumes
  both that pushed data (`"custom"`) *and* a "this node just finished"
  event (`"updates"`) as one combined stream.
- Requires Python >= 3.11 for the async context propagation it depends on
  - this project requires >= 3.12 already, so no new constraint.

This means the *actual* agentic loop - rewrite, route, retrieve, rerank,
evaluate, retry-if-insufficient, generate - can drive the UI's progress
display directly, not a fake generic spinner. Confirmed with the user this
is worth building (see Decisions).

**Intended outcome:** open the app, type a question, and watch the real
steps happen live ("Searching documents...", "Not enough - trying a
different search...", then the answer typing in token by token with
citations attached when it finishes) - not a multi-second blank wait
followed by a wall of text appearing all at once.

## What's being removed

- `app/api/chat.py`'s current plain-JSON `POST /chat` - replaced entirely
  by a streaming endpoint, not kept alongside it. One interface for chat,
  not two.
- `frontend/app/page.tsx`'s single Q&A box - replaced by the scrolling,
  streaming thread designed below.
- Everything else already built and measured stays: the agentic graph
  itself, the ingestion pipeline, the routing/corpus-context fix, the
  caption cleanup, all 173 existing tests. This is a new *interface* onto
  proven internals, not a rewrite of the RAG logic.

## Decisions

- **Server-Sent Events, not WebSockets.** Nothing in this app needs the
  client to push data mid-response - it's server-to-client the whole way
  (tokens, status, final citations). SSE is one-directional over plain
  HTTP, native to `StreamingResponse`, and doesn't need a persistent
  bidirectional channel for a use case that never sends anything back
  mid-stream. A "stop generating" button doesn't need WebSockets either -
  it just aborts the client's fetch and the server notices the disconnect
  (see Resilience below).
- **Only the generator node streams.** The other five nodes
  (rewrite/orchestrate/retrieve/rerank/evaluate) produce short internal
  decisions (a rewritten query, YES/NO, a ranked list) that are never
  shown to the user directly - streaming them token-by-token would add
  nothing. Only `generator_node`'s output is user-facing text, so it's the
  only node that changes from `await llm.complete(...)` to
  `async for token in llm.stream(...): writer(...)`.
- **Real step progress, not a generic spinner** (confirmed with you). Each
  node finishing emits a short status label. This is what makes the retry
  loop - the actual mechanism that prevents hallucination in this system -
  visible while it happens, which is a genuinely better demo than a static
  spinner that hides it.
- **Citations still resolve after the full text is known**, exactly like
  today (`generator.py`'s `_resolve_citations`, unit-tested already) - the
  server accumulates the streamed text itself and runs the *same*
  existing function once the stream ends, emitting one final event with
  the result. No parallel/duplicated citation logic, no change to that
  already-proven function at all.
- **`fetch()` + manual SSE parsing on the frontend, not `EventSource`.**
  `EventSource` is GET-only and can't carry the POST body a chat request
  needs (the question, session_id). `fetch()` + reading
  `response.body.getReader()` is the standard, well-established
  alternative - no new dependency, ~30 lines of parsing.
- **Everything decided in the prior brainstorm still holds**, carried
  forward rather than re-litigated: async document ingestion via
  `BackgroundTasks` + `asyncio.to_thread` (the concurrency bug is real and
  still applies here - see Backend #2), PDF-only for now, an in-memory
  upload-status ledger, conversation history as a derived view over the
  existing `messages` table (no new table), conversation titles from the
  first message rather than an LLM call, markdown rendering via
  `react-markdown`, no delete endpoints for documents or conversations.

## The SSE protocol

One `POST /chat` request, one streaming response, `text/event-stream`.
Every event is `event: <type>\ndata: <json>\n\n`.

| event | when | payload |
|---|---|---|
| `status` | a non-generator node finishes | `{"stage": "retrieve", "label": "Searching documents...", "detail": "5 excerpts found"}` |
| `delta` | each token from the generator | `{"text": "The"}` |
| `done` | the graph finishes | `{"answer": "...", "citations": [...], "session_id": "...", "needs_rag": true}` |
| `error` | anything raises mid-stream | `{"message": "..."}` |

Status labels, one small dict in the API layer (not spread across nodes -
nodes stay UI-agnostic, same separation of concerns the codebase already
uses elsewhere):
```python
STATUS_LABELS = {
    "query_rewriter": "Reading your question...",
    "orchestrator": "Deciding if a search is needed...",
    "retrieve": "Searching documents...",
    "rerank": "Ranking results...",
    "evaluator": "Checking if that's enough...",
    "increment_retry": "Not enough - trying a different search...",
    "generator": "Writing the answer...",
    "fallback": "Not enough information to answer confidently...",
}
```
The retry loop re-enters `query_rewriter` -> `retrieve` -> ... -> so these
labels can legitimately repeat (e.g. "Searching documents..." twice on a
retry) - the frontend just updates the same status line, no special
handling needed.

**Resilience, stated honestly rather than oversold:** the endpoint checks
`await request.is_disconnected()` between yields and stops consuming the
graph stream if the client is gone (closing the tab, hitting "stop"). This
is best-effort, not a hard guarantee - a single LLM call already in flight
when the disconnect is noticed can't always be interrupted mid-call
without the provider SDK supporting cancellation. It's a real
cost-control measure, not a claim that generation stops instantly.

## Architecture

```mermaid
flowchart TB
    classDef existing fill:#c4e1f9,stroke:#333,stroke-width:2px,color:black
    classDef new fill:#c4f9d0,stroke:#333,stroke-width:2px,color:black
    classDef fix fill:#f9c44a,stroke:#333,stroke-width:2px,color:black
    classDef user fill:#f9e1c4,stroke:#333,stroke-width:2px,color:black
    classDef db fill:#e1e1e1,stroke:#333,stroke-width:2px,color:black

    %% STREAMING CHAT - the centerpiece
    subgraph ChatStream["Streaming Chat (rebuilt)"]
        direction TB
        CH1[User sends message<br/>in scrolling thread]:::user --> CH2["fetch POST /chat<br/>ReadableStream reader"]:::new
        CH2 --> CH3["StreamingResponse<br/>text/event-stream"]:::new
        CH3 --> CH4["graph.astream(state,<br/>stream_mode=['custom','updates'])"]:::new
        CH4 --> CH5[Node finishes -> 'updates' event<br/>-> mapped to status label]:::new
        CH5 --> CH6["SSE event: status"]:::new
        CH4 --> CH7[generator_node calls<br/>llm.stream, writer per token]:::fix
        CH7 --> CH8["SSE event: delta<br/>(repeated per token)"]:::new
        CH4 --> CH9[Stream ends: same<br/>_resolve_citations as today]:::existing
        CH9 --> CH10[log_store.add_message x2<br/>+ log_request, unchanged]:::existing
        CH10 --> CH11["SSE event: done<br/>{answer, citations, session_id}"]:::new
        CH6 --> CH12[Status line updates<br/>live above the bubble]:::user
        CH8 --> CH13[Assistant bubble grows<br/>token by token,<br/>react-markdown render]:::user
        CH11 --> CH14[Bubble finalized,<br/>citations attached]:::user
    end

    %% UPLOAD - carried forward, unchanged reasoning
    subgraph Upload["Document Upload (carried forward)"]
        direction TB
        U1[User selects PDF]:::user --> U2["POST /documents"]:::new
        U2 --> U3["asyncio.to_thread(parser.parse)<br/>+ asyncio.to_thread(embedder.embed)"]:::fix
        U3 --> U4[BackgroundTask: existing<br/>ingestion pipeline]:::existing
        U4 --> U5[Ledger -> ready<br/>+ corpus.reset_cache]:::new
        U5 -.->|orchestrator sees new doc<br/>within seconds| CH4
    end

    %% HISTORY - carried forward, unchanged reasoning
    subgraph History["Conversation History (carried forward)"]
        direction TB
        H1["GET /sessions"]:::new --> H2["GROUP BY session_id<br/>over existing messages table"]:::new
        H3["GET /sessions/id/messages"]:::new --> H4["get_history(session_id,<br/>limit=200) - reused as-is"]:::existing
    end

    ChromaDB[(ChromaDB)]:::db
    BM25[(BM25)]:::db
    SQLite[(SQLite: messages/<br/>tables/figures)]:::db

    U4 -.->|writes| ChromaDB
    U4 -.->|writes| BM25
    CH4 -.->|reads| ChromaDB
    CH4 -.->|reads| BM25
    CH10 -.->|writes| SQLite
    H2 -.->|reads| SQLite
    H4 -.->|reads| SQLite
```

**What each color means, and why it's placed where it is:**
- **Orange (`CH7`, `U3`)** marks the two places where "does this actually
  work concurrently" was the real risk, not styling: `CH7` is where token
  streaming actually happens (verified live against the real model, not
  assumed), and `U3` is the concurrency fix from the last round
  (`asyncio.to_thread`) - without it, an upload still freezes the entire
  server, including this new streaming chat, for the minutes ingestion
  takes. Both are load-bearing, not decorative.
- **The dotted line `U5 -> CH4`** is the same corpus-cache-invalidation
  point as before: a just-uploaded document is retrievable within seconds
  of finishing, not up to 5 minutes later.

## Backend

### 1. `app/providers/llm/base.py` - `LLMProvider` gains `stream()`
```python
@abstractmethod
def stream(self, prompt: str, *, system: str | None = None) -> AsyncIterator[str]:
    """Yield text deltas as they arrive. complete() stays for the five
    internal-decision nodes that never stream; this is only for the one
    node whose output faces the user."""
```
- `OpenAIProvider`: `await self._client.chat.completions.create(..., stream=True)`,
  then `async for chunk in stream: yield chunk.choices[0].delta.content`
  when non-empty - the exact pattern verified live above.
- `QwenOllamaProvider`: Ollama's `/api/chat` with `"stream": true` returns
  newline-delimited JSON, each with `message.content` as the delta - this
  is Ollama's documented behavior; **not independently verified live in
  this session** (no local Ollama instance running), so this is the one
  piece worth a real smoke test before depending on it, called out
  explicitly in Verification rather than silently assumed equivalent to
  the OpenAI path.

### 2. `app/graph/nodes/generator.py` - streaming path
`generator_node` changes its RAG branch from one `await llm.complete(...)`
call to accumulating over `llm.stream(...)`, calling
`get_stream_writer()()` per token. The non-RAG (conversational) branch and
`_resolve_citations` are untouched - same function, called once on the
full accumulated text after the loop, exactly as today.

### 3. `app/api/chat.py` - rewritten around the SSE protocol above
`POST /chat` returns `StreamingResponse(generate(), media_type="text/event-stream")`
where `generate()` wraps `graph.astream(state, stream_mode=["custom","updates"])`,
translating each item per the protocol table, checking
`request.is_disconnected()` between yields. `log_store.add_message`/
`log_request` move to run after the stream completes (same data logged,
same `RequestLog` shape already built) rather than after a single
`ainvoke()` return.

### 4. `app/ingestion/pipeline.py`, `app/ingestion/status.py`,
   `app/api/documents.py`, `app/api/sessions.py`, `LogStore.list_sessions()`
Unchanged from the prior round's design - the reasoning there (async
ingestion, in-memory ledger, sessions as a derived view, no
delete endpoints) doesn't change based on chat becoming streaming. Not
re-justified here; see the decisions above for what's carried forward.

### 5. `app/main.py`
Register `chat`, `documents`, `sessions` routers. `pyproject.toml`: add
`python-multipart` (upload) - `react-markdown`-equivalent streaming needs
no new Python dependency, `StreamingResponse` is built into Starlette
(already a FastAPI dependency).

## Frontend

- **`frontend/lib/api.ts`** - `sendChatStream(query, sessionId, handlers)`:
  opens the `fetch`, reads the body via `getReader()`, decodes with
  `TextDecoder`, splits on `\n\n` for SSE records, parses `event:`/`data:`,
  calls `handlers.onStatus`/`onDelta`/`onDone`/`onError`. Also
  `uploadDocument`, `listDocuments`, `listSessions`, `getSessionMessages` -
  unchanged shape from the prior round.
- **`frontend/app/components/ChatPanel.tsx`** - the scrolling thread from
  before, now genuinely streaming: on `onDelta`, appends to the current
  assistant message's text in state (React re-renders that one bubble
  growing); on `onStatus`, shows a small transient line above the bubble
  (replaces itself as new stages arrive); on `onDone`, attaches citations
  and stops the "generating" state; a "Stop" button calls
  `AbortController.abort()` on the in-flight fetch. `react-markdown`
  renders the growing text as it streams - partial markdown (an unclosed
  `**bold`) renders as literal characters until closed, then snaps to
  formatted on the next token; accepted as a minor, well-understood
  streaming artifact, not a blocker.
- **`ConversationSidebar.tsx`, `DocumentsPanel.tsx`, layout, `localStorage`
  for last-active session** - unchanged from the prior round's design.
- New dependency: `react-markdown` (rendering). No new dependency for SSE
  parsing itself - hand-rolled, since the format is simple and a library
  would add more than it saves here.

## Tests

- **`tests/test_llm_streaming.py`** - `OpenAIProvider.stream()` and
  `QwenOllamaProvider.stream()` against a stubbed transport (no real
  network), confirming deltas are yielded incrementally and concatenate to
  the same text `complete()` would have returned.
- **`tests/test_generator_streaming.py`** - `generator_node`'s streaming
  path: tokens reach the writer in order, citations resolve identically to
  the existing non-streaming test cases in `tests/test_generator.py`
  (same `_resolve_citations`, so this mainly confirms the accumulation
  wiring, not re-testing citation logic already covered).
- **`tests/test_chat_api.py`** - FastAPI `TestClient` can read a streaming
  response; asserts the event sequence for a mocked graph run (status...,
  delta×N, done) and the error path (an exception mid-stream produces an
  `error` event, not a hung connection or a 500 with no body).
- Upload/sessions tests as already scoped in the prior round
  (`test_documents_api.py`, `test_status.py`, `test_sessions_api.py`,
  `test_logstore.py` additions) - unchanged.

## Verification

1. `pytest -q` - existing 173 + new tests green.
2. **Prove streaming survives the actual HTTP boundary**, not just inside
   Python: `curl -N -X POST localhost:8000/chat -d '{"query":"..."}' -H
   'Content-Type: application/json'` and watch `status`/`delta` events
   arrive incrementally in the terminal, not all at once when the request
   finishes. This is the direct successor to the live model test done
   during planning - same principle, now across the app's own boundary.
3. Browser: ask a question, watch the status line change through real
   stages, watch the answer type in token by token, confirm citations
   attach when it finishes.
4. Ask a question guaranteed to trigger a retry (or force `max_retries` to
   1 temporarily) and confirm "Not enough - trying a different search..."
   is genuinely visible, not just present in the code.
5. Click "Stop" mid-generation, confirm the bubble stops growing and the
   UI recovers cleanly (no stuck "generating" state).
6. If `LLM_PROVIDER=qwen` is ever actually used: a live smoke test of
   `QwenOllamaProvider.stream()` against a real Ollama instance before
   trusting it in production - flagged above as the one unverified path.
7. Upload + history verification steps carried forward unchanged from the
   prior round's plan (concurrent upload+chat responsiveness, non-PDF
   rejection, sidebar/reload persistence).

## Implementation Checklist

Ordered so nothing is built before what it depends on. Not started yet -
this is the ready-to-execute breakdown, checked off as work lands.

### Phase 0 - dependencies
- [ ] `pyproject.toml`: add `python-multipart`
- [ ] `frontend/package.json`: add `react-markdown`

### Phase 1 - streaming primitive (foundation everything else needs)
- [ ] `LLMProvider.stream()` added to the ABC (`app/providers/llm/base.py`)
- [ ] `OpenAIProvider.stream()` - `stream=True`, yield non-empty deltas
      (the exact pattern already verified live against the real endpoint)
- [ ] `QwenOllamaProvider.stream()` - Ollama `stream: true`, parse
      newline-delimited JSON deltas
- [ ] `tests/test_llm_streaming.py` - both providers, stubbed transport,
      deltas concatenate to the same text `complete()` would return

### Phase 2 - the graph learns to stream
- [ ] `generator_node`'s RAG branch: `llm.stream()` + `get_stream_writer()`
      per token instead of one `complete()` call; conversational branch and
      `_resolve_citations` untouched
- [ ] `tests/test_generator_streaming.py` - tokens reach the writer in
      order, citations still resolve correctly

### Phase 3 - the streaming chat endpoint
- [ ] `app/api/chat.py` rewritten: `StreamingResponse` +
      `graph.astream(state, stream_mode=["custom","updates"])` + the
      `STATUS_LABELS` map + `request.is_disconnected()` check
- [ ] `log_store.add_message`/`log_request` moved to fire after the stream
      completes (same `RequestLog` shape, just relocated)
- [ ] `tests/test_chat_api.py` - event sequence against a mocked graph
      (status..., delta x N, done), and the error path

### Phase 4 - document upload (independent of chat streaming, can run
  in parallel with Phase 3 if useful)
- [ ] `app/ingestion/pipeline.py` - extract `ingest_document()` out of
      `scripts/ingest_demo.py`; offload `parser.parse` and
      `embedder.embed` via `asyncio.to_thread`; `print()` -> `logger.info()`
- [ ] `scripts/ingest_demo.py` slimmed to call the extracted pipeline
- [ ] `app/ingestion/status.py` - in-memory upload-status ledger
- [ ] `app/api/documents.py` - `POST /documents` (validate, stream to
      `data/raw_docs/`, enforce size limit while writing, `BackgroundTasks`,
      rollback-on-failure via `delete_by_doc`, `corpus.reset_cache()` on
      success) + `GET /documents` (merge ledger + `list_documents()`)
- [ ] `tests/test_documents_api.py`, `tests/test_status.py`

### Phase 5 - conversation history (independent, small)
- [ ] `LogStore.list_sessions()` - ABC + `SQLiteLogStore` implementation
      (`GROUP BY session_id` over the existing `messages` table)
- [ ] `app/api/sessions.py` - `GET /sessions`, `GET /sessions/{id}/messages`
- [ ] `tests/test_sessions_api.py`, `test_logstore.py` additions

### Phase 6 - wire it together
- [ ] `app/main.py` - register `chat`, `documents`, `sessions` routers
- [ ] `pytest -q` - full suite green before touching the frontend
- [ ] Manual: `curl -N` against `/chat` - confirm events arrive
      incrementally over the real HTTP boundary, not buffered

### Phase 7 - frontend foundation
- [ ] `frontend/lib/api.ts` - types, `sendChatStream` (fetch + manual SSE
      parse), `uploadDocument`, `listDocuments`, `listSessions`,
      `getSessionMessages`
- [ ] `frontend/app/layout.tsx` - fix the leftover scaffold title

### Phase 8 - frontend components
- [ ] `frontend/app/components/ChatPanel.tsx` - scrolling thread, live
      status line, token-by-token bubble growth via `react-markdown`,
      Stop button (`AbortController`)
- [ ] `frontend/app/components/DocumentsPanel.tsx` - upload + polling
      status list
- [ ] `frontend/app/components/ConversationSidebar.tsx` - session list,
      relative dates, "+ New chat", click-to-reopen
- [ ] `frontend/app/page.tsx` - composes all three into the sidebar +
      main-column layout
- [ ] `localStorage` - remember last-active `session_id`

### Phase 9 - end-to-end verification
- [ ] Browser: ask a question, watch real status stages, watch the answer
      stream in, confirm citations attach at the end
- [ ] Force a retry (temporarily set `max_retries=1` or pick a question
      that triggers one) - confirm the retry status is genuinely visible
- [ ] Click Stop mid-generation - confirm clean recovery, no stuck state
- [ ] Upload a PDF while a chat is in progress - confirm chat keeps
      responding (the concurrency fix actually holding)
- [ ] Upload a non-PDF - confirm a clear error, not a hang or 500
- [ ] Two conversations in the sidebar, correct titles/ordering, reopening
      one repopulates its messages, "+ New chat" truly starts fresh
- [ ] Reload mid-conversation - confirm it reopens via `localStorage`
- [ ] If `LLM_PROVIDER=qwen` is ever used for real: live-verify
      `QwenOllamaProvider.stream()` against a real Ollama instance before
      trusting it (the one path not verified live during planning)
