# Frontend implementation checklist

Tracks the Next.js build of `prototype.html` ("Aura") against the plan.
One phase at a time, checked off as it lands.

## Phase 1 — Scaffold
- [ ] `npx create-next-app@latest frontend --typescript --app --no-tailwind --eslint`
- [ ] Add `react-markdown`
- [ ] `frontend/.env.local` with `NEXT_PUBLIC_API_BASE_URL=http://localhost:8000`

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
- [ ] `lib/types.ts` — TS types for all backend response shapes
- [ ] `lib/api.ts` — `listSessions`, `getSessionMessages`, `deleteSession`, `listDocuments`, `uploadDocument`
- [ ] `Sidebar` renders real sessions from `GET /sessions`
- [ ] `DocumentsView` renders real docs from `GET /documents`, polls while any `processing`
- [ ] Upload wired to `POST /documents`

## Phase 4 — Streaming chat
- [ ] `hooks/useChatStream.ts` — fetch + ReadableStream SSE parsing + `AbortController`
- [ ] `Composer` (shared between `ChatView` and `EmptyState`)
- [ ] `AssistantMessage` — status line → markdown answer → citation chips / fallback note
- [ ] `StatusLine` + `STAGE_COPY` map (all 8 backend stages)
- [ ] Stop button wired to abort
- [ ] "New chat" flow + session_id capture from `done` event

## Phase 5 — Polish
- [x] Theme toggle + `localStorage` persistence *(done in Phase 2 — needed for visual parity checking)*
- [ ] Last-active session restored on reload via `localStorage`
- [x] Placeholder SVG logo mark *(done in Phase 2 — `components/BrandGlyph.tsx`, swap for a real asset anytime)*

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
