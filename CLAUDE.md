# CLAUDE.md

This file provides guidance to Claude Code (claude.ai/code) when working with code in this repository.

## What this is

A full-stack grocery receipt price tracker: upload a receipt (photo or PDF), extract items via OCR, normalize product names across receipts/stores, and compare prices. See `backend/CLAUDE.md` and `frontend/CLAUDE.md` for subproject-specific guidance.

## Stack

- Backend: FastAPI + SQLAlchemy, SQLite for local dev, Python 3.13
- Frontend: Next.js 15 (App Router) + React 19 + TypeScript
- Auth: Supabase Auth (email/password + Google), verified server-side on every request
- OCR: Google Gemini via `google-genai`
- Geocoding: Google Maps Geocoding API (community price search by distance)

## Running the app locally

Two separate processes, run in parallel terminals:

```bash
# backend — http://localhost:8000
cd backend
source .venv/bin/activate
uvicorn app.main:app --reload

# frontend — http://localhost:3000
cd frontend
npm run dev
```

## CI gate

`scripts/ci.sh` is the single gate, run locally and by GitHub Actions on every PR/push to main (`.github/workflows/ci.yml`): locked-test check, backend `pytest` (replay tier), frontend `npm run lint`, `npm test` (Vitest), `npm run build`. It needs `backend/.venv` (or an active env) with `requirements.txt` and `frontend/node_modules` installed. Run it before opening a PR:

```bash
scripts/ci.sh
```

The golden tier (real Gemini/geocoding against `backend/test_receipts/`) is separate: `cd backend && pytest -m golden` locally, or the "Golden receipts" workflow (manual dispatch, and on PRs touching extraction/geocoding/corpus paths). Files listed in `locked-tests.txt` are locked acceptance tests: CI fails if a branch modifies, deletes or renames them; the list can only be appended to.

Backend env vars live in `backend/.env` (copy from `.env.example`); frontend env vars in `frontend/.env.local` (copy from `.env.local.example`). Both need matching Supabase project settings (`SUPABASE_URL`/key on the backend, `NEXT_PUBLIC_SUPABASE_URL`/key on the frontend) for auth to work end-to-end.

## Cross-cutting architecture

- **User scoping is the central invariant.** Every private row (`Receipt`, `ReceiptItem`, user-owned `Store`) carries a `user_id` that must match the Supabase-verified `current_user.id` on every read/write. See `backend/CLAUDE.md` for how this is enforced.
- **Sharing is opt-in and separate from private data.** A user's `share_prices_publicly` flag propagates to `is_public` on their `Receipt`/`ReceiptItem` rows. Community price results are a distinct, separately-filtered result set (`is_public = true` AND `user_id != current_user.id`), never merged into a user's own private results.
- **No formal migration tool.** `backend/app/migrations.py` runs additive, hand-written SQLite `ALTER TABLE` statements at startup to keep existing local databases usable as the schema evolves. There's no Alembic — new nullable columns need a matching entry there.

## Acceptance tests and expected failures

The product-first spec (`docs/specs/product-first-price-comparison.md`, issue #1) is delivered as tickets #4-#12. Their acceptance tests were written up front (#3) and are **locked** (`locked-tests.txt`; CI fails if a branch modifies, deletes or renames them):

- backend: `backend/tests/test_ticketNN_*.py`, each test tagged `@pytest.mark.ticket(N)`; helpers in `backend/tests/acceptance_support.py`. Run one ticket's tests with `pytest --ticket N`.
- frontend: `frontend/tests/tNN-*.test.tsx`, titled `[#N] ...`; helpers in `frontend/tests/acceptance.ts` and `frontend/tests/fixtures.tsx`. Run one ticket's with `npx vitest run -t "\[#N\]"`.
- the receipt corpus they are judged against (`backend/test_receipts/`) is locked too.

Tests that can't pass until their ticket lands are listed, by test id, in two **unlocked** manifests:

- `backend/tests/expected_failures.txt` - pytest node ids; each runs as `xfail(strict=True)`.
- `frontend/tests/expected-failures.txt` - `<file>::<title>` ids; each runs as Vitest `it.fails`.

Both are strict: a listed test must fail, and the run goes red (`XPASS(strict)` / "expected to fail") as soon as it passes. **How a ticket agent flips its tests:** implement the ticket until its tests pass, then delete their lines from the manifest(s). That deletion is the only change needed to "unmark" a test; never edit a locked test file. If your change also makes another ticket's listed test pass (e.g. a #6 community test that needs #7's endpoint), delete that line too. `backend/tests/test_expected_failures_manifest.py` (locked) enforces that a branch only removes manifest lines, except for tests in files that are new on that branch.

`scripts/ci.sh` is green when every unlisted test passes and every listed one fails.

## Agent skills

### Issue tracker

Issues and specs live in GitHub Issues on kwamcelo/grocery_savings (via `gh`). See `docs/agents/issue-tracker.md`.

### Triage labels

Default vocabulary: needs-triage, needs-info, ready-for-agent, ready-for-human, wontfix. See `docs/agents/triage-labels.md`.

### Domain docs

Single-context: `GLOSSARY.md` and `docs/adr/` at the repo root (created lazily). See `docs/agents/domain.md`.
