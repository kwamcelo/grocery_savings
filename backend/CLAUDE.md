# CLAUDE.md

This file provides guidance to Claude Code (claude.ai/code) when working with code in this repository's `backend/` directory.

## Commands

```bash
# setup
python3 -m venv .venv
source .venv/bin/activate
pip install -r requirements.txt

# run the API (reload on change) — http://localhost:8000
uvicorn app.main:app --reload

# seed demo data (stores, receipts, normalized products, aliases)
python -m app.seed --reset

# run all tests (replay tier: recorded Gemini/geocoding, no network, no keys)
pytest

# run a single test file / test
pytest tests/test_api.py
pytest tests/test_api.py::test_name_of_test -v

# golden tier: real Gemini + geocoding for the receipt corpus vs *_expected.json
# (needs GEMINI_API_KEY and GOOGLE_MAPS_API_KEY, from the env or backend/.env; skips without them)
pytest -m golden
pytest -m golden --env-file=/path/to/other/.env   # use `=`, not a space

# re-record Gemini + geocoding responses (real API calls) after adding/changing a receipt or the prompt
python -m tests.recordings --record                  # all receipts
python -m tests.recordings --record IMG_4254         # some receipts
python -m tests.recordings --record --geocoding-only # geocoding only
python -m tests.recordings --check                   # offline: anything missing/stale?
```

No linter or formatter is configured yet for the backend.

## Architecture

- `app/main.py` — all FastAPI routes, plus request-scoped business logic (product normalization/matching, unit-price comparison, search/compare aggregation). This file is doing a lot right now: routing, normalization heuristics, and response-shaping logic are all interleaved. **This is the primary cleanup target** — see "Known issues" below.
- `app/auth.py` — `get_current_user` dependency. Verifies the bearer token by calling Supabase's `/auth/v1/user` endpoint directly (not local JWT decoding), then upserts a local `User` row keyed by the Supabase user id. Local DB user id == Supabase user id; there is no separate mapping.
- `app/models.py` — SQLAlchemy models. `Store`, `Receipt`, and `ReceiptItem` all carry a nullable `user_id` FK to `User`.
- `app/migrations.py` — hand-written additive SQLite migrations run at startup (no Alembic). Adding a nullable column to an existing table requires adding an entry to `SQLITE_COLUMN_MIGRATIONS` here, or existing local `.db` files won't pick it up.
- `app/services/` — `ocr.py` (Gemini extraction), `parser.py` (fallback text parsing when structured OCR isn't available), `storage.py` (saved upload file handling), `geocoding.py` (Google Maps geocoding + distance calc for community price search).
- `app/seed.py` — demo data for local dev/tests.
- `tests/conftest.py` — overrides `get_db` and `get_current_user` with a fully in-memory SQLite DB and a `test-user`, so tests never hit the real Supabase or file-based DB. The `act_as` fixture switches the acting user (`act_as("other-user")`, or `with act_as("other-user"): ...`) so privacy/community tests use real requests from two users. Outside the golden tier, autouse fixtures block outbound network and replace `extract_receipt_from_image` / `geocode_address` with replays from `tests/recordings/`.
- Receipt corpus: `test_receipts/<name>.<jpg|HEIC|pdf>` + `<name>_expected.json`. `tests/corpus.py` discovers it, `tests/recordings.py` records/replays it (Gemini recordings are keyed by file sha256 and prompt sha256, so a changed file or prompt is caught as stale), `tests/golden_compare.py` holds the golden tolerances and `NOT_YET_PRODUCED` — the expected-file fields the app doesn't produce yet; remove a field from that set when a ticket starts producing it. To add a receipt: drop in the image and expected file, then `python -m tests.recordings --record <name>`.
- Locked acceptance tests: paths listed in `/locked-tests.txt` must not be modified, deleted or renamed by a branch (`scripts/check_locked_tests.py`, run by `scripts/ci.sh`). Branches may only append to that list.

## Data access pattern (do not break this)

Every endpoint that touches private data takes `current_user: User = Depends(get_current_user)` and filters by it — e.g. `visible_item_filter(user)` (`ReceiptItem.user_id == user.id`), `Receipt.user_id == current_user.id`. The `current_user.id` always comes from the Supabase-verified token, never from a client-supplied value. When adding new endpoints or queries over `Receipt`/`ReceiptItem`/user-owned `Store` rows, filter by `current_user.id` the same way — don't introduce a path that returns rows by id alone without an ownership check.

Public/community data is a deliberately separate query path: `ReceiptItem.is_public.is_(True)` AND `ReceiptItem.user_id != current_user.id`. Keep these two paths (private vs. community) separate rather than merging filters, so it stays obvious which result set a row came from.

## Known issues / cleanup goals

The API surface in `app/main.py` grew organically and needs refining — endpoint naming and grouping are inconsistent (e.g. `/items/search` vs `/products/search` vs `/items/compare` vs `/products/{id}/price-history`), and request-handling is mixed with normalization/matching logic that arguably belongs in `services/`. When restructuring, preserve the user-scoping and public/private separation described above — those are the parts that must not regress.
