# Grocery Savings

A full-stack grocery receipt price tracker. Upload receipt images, review OCR output, normalize product names, and compare grocery prices across stores with unit-price awareness.

## Screenshots

Add screenshots to `docs/screenshots/` before publishing the portfolio page.

| Dashboard | OCR Review | Product Search | Price Compare |
| --- | --- | --- | --- |
| `docs/screenshots/dashboard.png` | `docs/screenshots/ocr-review.png` | `docs/screenshots/search.png` | `docs/screenshots/compare.png` |

## Features

- Receipt photo and PDF upload with local file storage.
- OCR extraction through Google Gemini.
- Supabase-backed email/password and Google sign-in.
- Per-user receipt ownership with optional public item-price sharing.
- Account page with sharing controls and account deletion confirmation.
- Editable OCR review screen before saving.
- Store name, location, purchase date, item name, purchased quantity, unit, receipt unit price, and total item price capture.
- Normalized products and aliases so `MANGO MX`, `MEX MANGO`, and `MANGOS` can map to `Mexican Mango`.
- Fuzzy product normalization suggestions with confirm/reject controls.
- Product search across normalized product names, aliases, and raw receipt item names.
- Price comparison by store that prefers receipt-provided unit prices, then calculates unit prices from quantity/unit when needed.
- Clear warnings when comparisons fall back to total price because unit-price, quantity, or unit data is missing.
- SQLite seed data for demos and backend tests.

## Stack

- Frontend: Next.js, React, TypeScript
- Backend: FastAPI, Python
- Database: SQLite for local development
- ORM: SQLAlchemy
- Auth: Supabase Auth
- OCR: Google Gemini via `google-genai`

## Project Structure

```text
.
|-- backend/
|   |-- app/
|   |   |-- main.py
|   |   |-- models.py
|   |   |-- schemas.py
|   |   |-- seed.py
|   |   |-- migrations.py
|   |   `-- services/
|   |       |-- ocr.py
|   |       |-- parser.py
|   |       `-- storage.py
|   |-- tests/
|   |-- test_receipts/
|   |-- data/
|   |-- requirements.txt
|   `-- .env.example
|-- frontend/
|   |-- app/
|   |-- components/
|   |-- lib/
|   `-- package.json
`-- README.md
```

## Backend Setup

```bash
cd backend
python3 -m venv .venv
source .venv/bin/activate
pip install -r requirements.txt
cp .env.example .env
python -m app.seed --reset
uvicorn app.main:app --reload
```

The API runs at `http://localhost:8000`.

For Gemini OCR, add your API key to `backend/.env`:

```env
GEMINI_API_KEY=your-api-key
GEMINI_MODEL=gemini-3.5-flash
```

For account support, add the same Supabase project settings to the backend:

```env
SUPABASE_URL=https://your-project.supabase.co
SUPABASE_PUBLISHABLE_KEY=your-publishable-key
# Optional: enables deleting the Supabase Auth user from the app.
SUPABASE_SERVICE_ROLE_KEY=your-service-role-key
```

For community price distance search, add a Google Maps Geocoding API key:

```env
GOOGLE_MAPS_API_KEY=your-google-maps-api-key
```

Stores are geocoded in the background after a receipt is saved when a store
address is available and that store does not already have coordinates.

If Gemini rejects the key as invalid, replace `GEMINI_API_KEY` with a valid key
from Google AI Studio and restart the backend.

Most API endpoints require a `Bearer` token from Supabase Auth. Useful endpoints:

- `GET /health`
- `GET /ocr/config`
- `POST /receipts/upload` for OCR preview
- `POST /receipts` for saving reviewed receipt data
- `GET /products/search?q=Mexican%20mangos`
- `GET /products/{product_id}/price-history`
- `GET /items/compare?name=milk`

## Frontend Setup

```bash
cd frontend
npm install
cp .env.local.example .env.local
npm run dev
```

The app runs at `http://localhost:3000`.

Add your Supabase browser settings to `frontend/.env.local`:

```env
NEXT_PUBLIC_SUPABASE_URL=https://your-project.supabase.co
NEXT_PUBLIC_SUPABASE_PUBLISHABLE_KEY=your-publishable-key
```

Enable email/password and Google sign-in in the Supabase dashboard. Add
`http://localhost:3000/account/reset-password` to the allowed auth redirect URLs
so password reset emails return to the app. The frontend keeps users signed in
through Supabase sessions and sends the access token with API requests.

Browser geolocation is used only at search time to filter community prices by
distance. Users can also enter a postal code, which the backend geocodes for
that search.

## Demo Data

Load sample stores, receipts, normalized products, and aliases:

```bash
cd backend
source .venv/bin/activate
python -m app.seed --reset
```

Try these demo queries:

- `Mexican mangos`
- `milk`
- `spinach`
- `bananas`

The `backend/test_receipts/` folder is used by tests for upload coverage when receipt images are present.

## Database Schema

- `users`: Supabase user id, email, display name, sharing preference, and local creation timestamp.
- `stores`: store name, optional location text, and optional `user_id`.
- `receipts`: uploaded receipt metadata, raw OCR text, purchase date, image path, `store_id`, `user_id`, and public price-sharing preference.
- `receipt_items`: raw item name, total price, purchased quantity, unit, optional receipt unit price, optional receipt unit price unit, purchase date, store, receipt, normalized product link, `user_id`, and public visibility flag.
- `normalized_products`: canonical product names such as `Mexican Mango`.
- `product_aliases`: receipt text aliases that map back to normalized products.

Normalized products and aliases are global. Receipts remain private to the user
who uploaded them, while item prices can be included in search and comparison
for other signed-in users only when the uploader chooses to share prices.

## OCR Limitations

OCR quality depends heavily on image quality. Blurry receipts, shadows, rotated images, thermal-paper fading, store-specific formatting, and abbreviated product names can all reduce accuracy. The app intentionally adds a review screen before saving because OCR and receipt parsing should be treated as suggestions, not truth.

The current parser is simple and modular. It looks for:

- a likely store name near the top
- address-like lines
- common purchase date formats
- item lines ending in a price
- simple quantity/unit tokens such as `2L`, `1 lb`, `500g`, or `12 ct`
- receipt-provided unit prices such as `$1.99/lb` or `3 @ $0.69`

## Testing

One script runs every check, locally and in GitHub Actions on each PR:

```bash
# once: backend/.venv with requirements.txt, and `npm ci` in frontend/
scripts/ci.sh
```

It runs the locked-test check, backend `pytest`, frontend lint, Vitest and the production build.

Backend tests (`cd backend`):

```bash
pytest                                   # replay tier: no network, no API keys
pytest -m golden                         # golden tier: real Gemini + geocoding vs expected files
python -m tests.recordings --record      # re-record Gemini + geocoding responses (real API calls)
python -m tests.recordings --check       # offline check for missing/stale recordings
```

The receipt corpus lives in `backend/test_receipts/` (an image plus `<name>_expected.json`
per receipt). Gemini and geocoding responses for it are committed in
`backend/tests/recordings/` and replayed by the default test run. The golden tier needs
`GEMINI_API_KEY` and `GOOGLE_MAPS_API_KEY` and skips without them; on GitHub it runs as the
"Golden receipts" workflow (manually, and on PRs touching extraction, geocoding or the corpus).

Frontend tests (`cd frontend`): `npm test` (Vitest + React Testing Library).

Test files listed in `locked-tests.txt` are locked acceptance tests: CI fails if a branch
modifies, deletes or renames them (`python3 scripts/check_locked_tests.py --base origin/main`).

## Future Improvements

- Replace lightweight SQLite migrations with Alembic.
- Store image files in object storage for production.
- Add stronger local JWT verification for Supabase tokens to avoid a network verification call on every request.
- Add receipt image preprocessing before OCR.
- Add store-specific parsing rules and parser confidence scores.
- Add barcode or SKU support for stronger product normalization.
- Add human review queues for uncertain product matches.
- Add charts for price trends over time.
- Add export to CSV.
