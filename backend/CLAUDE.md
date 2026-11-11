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

# wipe and seed demo data (product groups, variants, aliases, chain+branch stores, deals);
# the demo user shares publicly, so you see it as community prices. --user-id adds a
# private copy for your Supabase user id.
python -m app.seed --reset
python -m app.seed --reset --user-id <your-supabase-user-id>

# delete uploads never attached to a receipt within 24 h (#12)
python -m app.jobs purge-uploads

# run all tests (replay tier: recorded Gemini/geocoding, no network, no keys)
pytest

# run a single test file / test
pytest tests/test_api.py
pytest tests/test_api.py::test_name_of_test -v

# run one ticket's acceptance tests (see the root CLAUDE.md for expected failures)
pytest --ticket 7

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
- `app/models.py` — SQLAlchemy models. `Store`, `Receipt`, `ReceiptItem`, `NormalizedProduct` and `ProductAlias` carry a `user_id` FK to `User`. The product-first domain:
  - `ProductGroup` — shared catalog ("Ginger", "Tomato Sauce"), not user-owned, unique by normalised name.
  - `NormalizedProduct` — a user-owned **variant** in one group; identity is (group, brand, attributes), e.g. Tomatoes / no brand / `{"organic": true}`. `attributes` is JSON; false booleans count as absent.
  - `ProductAlias` — per user: canonicalised receipt line -> product, unique on (user, alias).
  - `Store` — chain + branch (`chain` defaults to the name: an independent store is a chain of one), printed `location_text`, geocoded `address`, `location_source` ("address" / "name" / none).
  - `ReceiptItem` — `price` is what was paid; `regular_price` (before card/multi-buy discounts) and `deal` (text as printed); `source_line` is the printed line aliases key on.
  - `ReceiptUpload` — a stored receipt file, referenced by its server-issued id (#12).
- `app/schemas.py` — request/response shapes, mirrored in `frontend/lib/api.ts`. Shapes and fields marked `(#N)` belong to ticket N.
- `app/migrations.py` — hand-written additive SQLite migrations run at startup (no Alembic). Adding a nullable column to an existing table requires adding an entry to `SQLITE_COLUMN_MIGRATIONS` here, or existing local `.db` files won't pick it up. New tables come from `create_all`. A database from before per-user aliases keeps a global unique constraint on `product_aliases.alias` that SQLite can't drop; wipe it with `python -m app.seed --reset`.
- `app/jobs.py` — maintenance jobs (`purge-uploads`, #12).
- `app/services/` — `ocr.py` (Gemini extraction), `parser.py` (fallback text parsing when structured OCR isn't available), `storage.py` (where receipt files are written), `receipt_files.py` (upload ids: record, ownership-checked claim on save, 24 h purge; #12), `account.py` (account deletion's local part: files and rows, committed before the Supabase login is deleted; #12), `geocoding.py` (Google Maps geocoding + distance calc), `stores.py` (#5: chain resolution, store lookup, branch matching, background store geocoding), `product_visibility.py` (#6: which products a user may see - own products with own aliases, plus other users' products on publicly shared items, without their aliases; used by `GET /products` and upload suggestions/legacy matching), `search.py` (product-first search, #7: step-1 product matching, step-2 unit-price ranking and sections; its docstring lists where #8/#9/#11 plug in)
- `app/seed.py` — demo data for local dev (`run(engine, reset, user_ids)`; tests call it with their own engine, because `python -m app.seed` uses `backend/.env`'s `DATABASE_URL`).
- `tests/conftest.py` — overrides `get_db` and `get_current_user` with a fully in-memory SQLite DB and a `test-user`, so tests never hit the real Supabase or file-based DB. The `act_as` fixture switches the acting user (`act_as("other-user")`, or `with act_as("other-user"): ...`) so privacy/community tests use real requests from two users. Outside the golden tier, autouse fixtures block outbound network and replace `extract_receipt_from_image` / `geocode_address` (and `request_geocode_payload`, the HTTP boundary) with replays from `tests/recordings/`. Receipt files go to a per-test `upload_dir` (`RECEIPT_UPLOAD_DIR`). It loads `tests/expected_failures_plugin.py` (locked): `@pytest.mark.ticket(N)`, `--ticket N`, and the strict expected-failure manifest `tests/expected_failures.txt`.
- `tests/acceptance_support.py` (locked) — helpers the ticket tests share: upload/save the corpus, `populate_catalog` (the corpus saved by `catalog-user`), `find_product`, `compare_prices`, `geocode_misses`.
- Receipt corpus: `test_receipts/<name>.<jpg|HEIC|pdf>` + `<name>_expected.json` (locked). `tests/corpus.py` discovers it, `tests/recordings.py` records/replays it (Gemini recordings are keyed by file sha256 and prompt sha256, so a changed file or prompt is caught as stale), `tests/golden_compare.py` holds the golden tolerances and `NOT_YET_PRODUCED` — the expected-file fields the app doesn't produce yet; remove a field from that set when a ticket starts producing it. To add a receipt: drop in the image and expected file, then `python -m tests.recordings --record <name>`.
- Locked acceptance tests: paths listed in `/locked-tests.txt` must not be modified, deleted or renamed by a branch (`scripts/check_locked_tests.py`, run by `scripts/ci.sh`). Branches may only append to that list. How expected failures are flipped: root `CLAUDE.md`, "Acceptance tests and expected failures".

## Product-first endpoints (issue #1)

New endpoints return 501 until their ticket lands; old ones keep working until their replacement does.

| Endpoint | Ticket |
| --- | --- |
| `GET /search/products?q=` — step 1: my matching product variants | #7 |
| `GET /search/products/{id}/prices?lat&lng&radius_km&price_basis&shelf_price&shelf_unit&shelf_text` — step 2: sections `exact`, `same_group`, `cant_compare`, `distance_unknown`, `community`, plus `shelf` | #7 (core), #8 `price_basis`, #9 `shelf_*`, #11 radius/distance |
| `GET /groups?q=` — shared catalog groups for the move picker | #10 |
| `POST /items/{id}/group` `{group_id}` or `{new_group_name}` — move my item, record my alias | #10 |
| `POST /receipts/upload` — adds `upload_id` (#12), per-line group/brand/attributes/regular price/deal/needs_review (#4), `store_chain` + `store_lookup` (#5) | #4, #5, #12 |
| `POST /receipts` — accepts `upload_id` (#12, rejects `image_path`), `store_chain`/`store_lookup` (#5), per-item group/brand/attributes/regular price/deal (saved already, see below) | #4, #5, #12 |
| `GET /products` — only my products plus publicly shared ones | #6 |
| `DELETE /account` — files and rows first, Supabase login last | #12 |
| retired (removed): `GET /items/search`, `GET /items/compare`, `GET /products/search`, `GET /products/{id}/price-history` | #7 |

Already implemented by #3 so the slices can work in parallel: `POST /receipts` saves an item with a `group` (or `group_id`) as the user's variant (group, brand, attributes), created if new, records the line as the user's alias, and stores `regular_price` (defaults to `price`), `deal` and `source_line`; an item without a group uses the user's own alias for its line before the legacy name matching. Stores are chain + branch (#5, `app/services/stores.py`): the upload preview resolves the chain (known chains are recognised in franchise names, e.g. "SIMON'S NF VANCOUVER ALMA" -> No Frills; otherwise the store is a chain of one) and looks the store up by printed address or, with no address, by name; saving matches the user's store of the same chain within 100 m of the confirmed lookup. A save without a `store_lookup` is geocoded in a background task that uses the request's own database bind.

## Data access pattern (do not break this)

Every endpoint that touches private data takes `current_user: User = Depends(get_current_user)` and filters by it — e.g. `visible_item_filter(user)` (`ReceiptItem.user_id == user.id`), `Receipt.user_id == current_user.id`. The `current_user.id` always comes from the Supabase-verified token, never from a client-supplied value. When adding new endpoints or queries over `Receipt`/`ReceiptItem`/user-owned `Store` rows, filter by `current_user.id` the same way — don't introduce a path that returns rows by id alone without an ownership check.

Public/community data is a deliberately separate query path: `ReceiptItem.is_public.is_(True)` AND `ReceiptItem.user_id != current_user.id`. Keep these two paths (private vs. community) separate rather than merging filters, so it stays obvious which result set a row came from.

## Known issues / cleanup goals

The API surface in `app/main.py` grew organically and needs refining — endpoint naming and grouping are inconsistent (e.g. `/items/search` vs `/products/search` vs `/items/compare` vs `/products/{id}/price-history`), and request-handling is mixed with normalization/matching logic that arguably belongs in `services/`. When restructuring, preserve the user-scoping and public/private separation described above — those are the parts that must not regress.
