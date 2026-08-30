# Frontend implementation checklist

Tracks the Next.js build of `prototype.html` ("Aura") against the plan.
One phase at a time, checked off as it lands.

## Phase 1 — Scaffold
- [x] `npx create-next-app@latest frontend --typescript --app --no-tailwind --eslint`
- [x] Add `react-markdown`
- [x] `frontend/.env.local` with `NEXT_PUBLIC_API_BASE_URL` (currently `:8010` — this sandbox has an unrelated service squatting on 8000, see Phase 3 note)

## Phase 2 — Static shell (visual parity first)
- [x] `globals.css` — tokens (both themes) + component styles ported from `prototype.html`
- [x] Fonts (Inter, Outfit, JetBrains Mono) — via `next/font/google` self-hosted, not manual `<link>`s (avoids an external request + a Next.js lint warning; same fonts/weights)
- [x] `layout.tsx` — pre-paint theme script via `next/script` `beforeInteractive` (no light-flash on load)
- [x] `page.tsx` + view-switching shell for all 3 views (chat / empty / documents), hardcoded mock data (`lib/mockData.ts`, replaced in Phase 3)
- [x] Placeholder brand mark (`BrandGlyph.tsx`) — pulled forward from Phase 5, needed for shell parity
- [x] Working theme toggle — pulled forward from Phase 5, needed to check both palettes now
- [x] `npm run lint` + `npx tsc --noEmit` clean; dev server boots with no console/hydration errors (verified via background server + log inspection)
- [ ] **Your turn**: open http://localhost:3000 next to `prototype.html` and confirm visual parity (dev server left running)

## Phase 3 — Read-only data wiring
- [x] `lib/types.ts` — TS types for all backend response shapes
- [x] `lib/api.ts` — `listSessions`, `getSessionMessages`, `deleteSession` (not called yet — no delete UI built), `listDocuments`, `uploadDocument`
- [x] `hooks/useSessions.ts`, `hooks/useDocuments.ts` — fetch-on-mount + error state; documents hook also polls every 3s while anything is `processing`
- [x] `Sidebar` renders real sessions from `GET /sessions`, grouped by recency (`lib/dateGroups.ts`)
- [x] `ChatView` rewritten to render a real multi-turn message list (was a single mock Q&A pair) — clicking a session fetches `GET /sessions/{id}` and shows its history
- [x] Fixed a real bug in `AssistantMessage`: citations must be `undefined` (unknown) for loaded history vs. an empty array (a genuine decline) — history has no persisted citations, so treating `[]` as "declined" would've mislabeled every historical answer as a fallback
- [x] `DocumentsView` renders real docs from `GET /documents`; dropped the Size/Uploaded columns and CSV messaging from the prototype since the backend doesn't return those fields and is PDF-only
- [x] Upload wired to `POST /documents`, errors surfaced inline (413 size limit, 400 non-PDF)
- [x] Verified against the live backend: started it, confirmed `GET /sessions`/`GET /documents` responses match the TS types field-for-field (5 real sessions, 2 real documents returned)
- [x] `npm run lint` + `npx tsc --noEmit` clean
- [x] Found and fixed a second real hydration bug along the way: the pre-paint theme script sets `data-theme` on `<html>` from `localStorage`, which the server can't know — needs `suppressHydrationWarning` on that element specifically (the documented pattern for this exact case)
- [ ] **Not verified**: actual in-browser interaction (clicking a session, uploading a file) — no browser automation tool available this session; please click through it yourself

## Phase 4 — Streaming chat
*Built independently (commits `5e89b93`, `769c2366`), reviewed and fixed here rather than built from scratch.*
- [x] `hooks/useChatStream.ts` — fetch + ReadableStream SSE parsing + `AbortController`; parsing verified against a live `curl -N /chat` response, matches `chat.py`'s exact `event:\ndata:\n\n` framing
- [x] `Composer` (shared between `ChatView` and `EmptyState`) — unchanged from Phase 2
- [x] `AssistantMessage` — status line → markdown answer → citation chips / fallback note; respects the Phase 3 `citations: undefined` (history) vs `[]` (live decline) distinction correctly
- [x] `StatusLine`, real backend stage labels shown live (no separate `STAGE_COPY` map was built — the plan's original idea; what shipped instead just renders the backend's own `label` verbatim, which is simpler and fine)
- [x] Stop button wired to `AbortController.abort()`
- [x] "New chat" flow + `session_id` capture from the `done` event
- [x] **Found and fixed a real bug**: `streamingMessage` was never cleared after a turn completed, so the just-finished answer rendered twice (once from the refreshed persisted history, once from the still-populated stream state) — and would bleed into whatever session you opened next, since switching sessions didn't clear it either. Added `reset()` to the hook, called on new-chat, session-switch, and right after a completed turn's history refetch lands.
- [ ] Minor, not fixed (flagged for your call): citation chip numbers are reassigned by array position (`i+1`) rather than the backend's original citation index — if the model ever cites out of order (e.g. only `[2]`, never `[1]`), the chip number won't match the inline bracket in the answer text.

## Phase 5 — Polish
- [x] Theme toggle + `localStorage` persistence *(done in Phase 2)*
- [x] Last-active session restored on reload via `localStorage` *(commit `769c2366`)*
- [x] Real logo asset (`public/logo.jpg`) wired into `BrandGlyph.tsx` via `next/image` `fill`
- [x] **Found and fixed a real bug**: the `<img>` swap had no sizing — a 1024×1024 image with no CSS would've rendered clipped to a meaningless fragment inside the 24–56px badge. Switched to `next/image` with `fill` (needs `position: relative` on the container, added to `.brand-glyph`/`.empty-glyph`) — also clears the plain-`<img>` Next.js lint warning properly instead of suppressing it.
- [ ] **Design call for you**: `logo.jpg` is a full lockup (icon + "AURA AI SAAS" wordmark + tagline), not an icon-only glyph. Correctly sized, it still squeezes the whole lockup into a 24–56px circle — legible-ish but busy. A cropped icon-only version would read much better at that size; the full lockup would look better used larger somewhere (e.g. a future landing/login page).

## Phase 6 — Verification
- [ ] Real question → live status stages → streamed answer → citations attach
- [ ] Retry path visibly shown (`increment_retry`)
- [ ] Stop mid-stream recovers cleanly
- [ ] Out-of-corpus question → fallback note renders
- [ ] Upload PDF mid-chat → chat stays responsive
- [ ] Upload non-PDF → clean 400 handled in UI
- [ ] Two conversations in sidebar, correct order/titles, reopen repopulates history
- [ ] Reload mid-conversation restores session
- [ ] Both themes fully legible, no unstyled token
