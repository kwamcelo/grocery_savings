# CLAUDE.md

This file provides guidance to Claude Code (claude.ai/code) when working with code in this repository's `frontend/` directory.

## Commands

```bash
npm install
npm run dev     # http://localhost:3000
npm run build
npm run lint
npm test        # Vitest + React Testing Library (jsdom), runs once
npx vitest      # watch mode
```

Tests live in `*.test.ts(x)` files (e.g. `tests/smoke.test.tsx`); setup is `vitest.config.mts` + `vitest.setup.ts` (jest-dom matchers). ESLint uses `eslint.config.mjs` (`next/core-web-vitals` + `next/typescript`). The whole repo's CI gate is `scripts/ci.sh` (see root `CLAUDE.md`).

Locked acceptance tests for the product-first tickets live in `tests/tNN-*.test.tsx` (titles `[#N] ...`; run one ticket with `npx vitest run -t "\[#N\]"`). They render the real page with RTL and `@testing-library/user-event` against a mocked `lib/api.ts` (`apiMocks()` in `tests/fixtures.tsx`; an unconfigured API call rejects), and query only by role, label and text. **The page contract a ticket must meet is the header comment of its test file** (heading names, article names, button and field labels). `tests/acceptance.ts` registers them and reads the strict expected-failure manifest `tests/expected-failures.txt` (see root `CLAUDE.md`).

## Architecture

- Next.js 15 App Router, React 19, TypeScript, no CSS framework — styling is hand-written in `app/globals.css`.
- `app/` — one directory per route (`account/`, `account/details/`, `account/reset-password/`, `compare/`, `search/`, `upload/`), each a `page.tsx`. `app/layout.tsx` is the root layout.
- `components/` — `AppNav.tsx` (nav bar), `AuthProvider.tsx` (Supabase session/auth context), `ResultTable.tsx` (shared search/compare results table).
- `lib/supabase.ts` — Supabase client instance.
- `lib/api.ts` — single file holding every backend response/request TypeScript type plus every fetch wrapper function (`fetchAccount`, `saveReceipt`, `searchItems`, `compareItems`, etc.). Every authenticated call pulls the Supabase session and attaches `Authorization: Bearer <access_token>` (see `lib/api.ts:350-358`). This is the one place that talks to the backend — new API calls should go here, not be inlined in page components. Product-first wrappers (#3; their endpoints return 501 until their ticket lands): `findProducts` and `compareProductPrices` (#7, with #8/#9/#11 options), `listGroups` and `moveItemToGroup` (#10). The `/search` page becomes the product-first search in #7, which also retires `compare/` and the old `searchItems`/`compareItems` calls.
- `lib/password.ts` — password validation helpers (used on the reset-password page).
- `API_URL` resolves to `/api` by default; in dev, `next.config.mjs` rewrites `/api/:path*` to the FastAPI backend (`API_URL` env var, defaulting to `http://127.0.0.1:8000`).

## Notes

- Auth state (sign in/out, session) is handled via `AuthProvider.tsx` wrapping the app; pages assume a session may or may not be present and should handle the signed-out case.
- No frontend cleanup plan has been finalized yet — check with the user before assuming a specific refactor direction here (unlike `backend/CLAUDE.md`, which has agreed-on cleanup goals for the API).
