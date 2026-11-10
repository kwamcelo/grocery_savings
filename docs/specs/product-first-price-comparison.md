# Spec: Product-first, location-aware price comparison

Status: ready-for-agent
Source: grilling session, 2026-11-10

## Problem Statement

I scan my grocery receipts so that later — often while standing in a store looking at an item, e.g. a piece of organic ginger — I can open the app on my phone and see whether that exact item is cheaper somewhere else nearby.

Today the app can't answer that reliably:

- Searching "tomato" returns every receipt line containing the text, so tomato sauce, tomato paste and fresh tomatoes are ranked against each other. "Cheapest store" is often wrong.
- Plurals and receipt abbreviations aren't handled ("tomatoes" doesn't find `TOMATO ROMA`).
- Each store is represented by its lowest price ever, so a sale from months ago beats current prices.
- Per-kg, per-item and total-only prices are ranked in one list as if comparable.
- Stores are identified by name only, so different branches of a chain merge, and distance can't be meaningful.
- Distance and radius only apply to community prices; my own prices ignore location, and I have to re-enter my location every visit.
- Product names and aliases are global, so names from other users' private receipts leak into my product list and into match suggestions.
- Uploaded receipt files are trusted by client-supplied path, never cleaned up, and survive account deletion.

## Solution

Search becomes product-first and location-aware, built around one question: *"is this item cheaper somewhere near me right now?"*

- When I scan a receipt, Gemini assigns each line a **product group** (e.g. "Ginger"), a **brand**, and **attributes** (e.g. organic, size). I only review lines the system is unsure about.
- When I search, I pick a specific product variant ("Organic Ginger"). Stores are ranked by their **most recent** price, compared only within the same unit basis. Other variants in the same group ("Ginger", conventional) appear below, tagged, usually cheaper.
- Each result card says how far away the store is. One radius filters both my prices and community prices; results stay sorted by price.
- I can type the shelf price in front of me and see how each store compares to it.
- If a line was grouped wrongly (e.g. ginger ale under Ginger), I fix it right from the search result and it stays fixed for future receipts.
- Stores are modelled as chain + branch; independent stores are a chain of one.
- My products and aliases are private; the group catalog is shared so community prices line up.

## User Stories

### Scanning and grouping

1. As a shopper, I want each scanned receipt line assigned to a product group automatically, so that I don't have to categorise a 30-item receipt by hand.
2. As a shopper, I want brand and attributes (organic, size, variety) extracted from receipt abbreviations like `ORG` or `PC`, so that variants are distinguished without my input.
3. As a shopper, I want grouping to be the most reliable part of extraction, so that items land in the right comparison even if brand/attributes are imperfect.
4. As a shopper, I want only uncertain lines flagged for review on upload, so that saving a receipt stays fast.
5. As a shopper, I want confident lines collapsed but still editable before saving, so that I can correct anything I happen to notice.
6. As a shopper, I want a line like `GingerAle, Canada Dry` not to be grouped as Ginger, so that drinks don't pollute produce comparisons.
7. As a shopper, I want a line flagged when Gemini's group doesn't closely match an existing group, so that new or odd groups get my attention.
8. As a shopper, I want my corrections on upload remembered as my aliases, so that the same receipt line is grouped correctly next time.
9. As a shopper, I want sizes (e.g. 680ml, 1.2lb) captured as attributes, so that packaged goods of different sizes are distinguishable variants.

### Stores

10. As a shopper, I want each branch of a chain to be its own store, so that "Save-On-Foods Broadway" and "Save-On-Foods Kitsilano" don't blur together.
11. As a shopper, I want independent local stores to work with no extra steps, so that I can compare small shops as easily as chains.
12. As a shopper, I want two receipts from the same branch matched to one store even if the address is written differently, so that branch history isn't split.
13. As a shopper, I want receipts with no printed address (e.g. "Save-On-Foods UBC") to be looked up by store name, with the found address shown on upload for me to confirm, so that big chain branches still get distances.
13a. As a shopper, I want a receipt whose store can't be found by address or name to fall back to the store name only, so that it still counts even if location is unknown.
14. As a shopper, I want the store's location geocoded automatically from the receipt address, so that distances work without my input.

### Search

15. As a shopper, I want to type "ginger" and see a short list of products I've bought, so that I can pick the exact variant I'm looking at.
16. As a shopper, I want the product step skipped when only one product matches, so that common searches are one step.
17. As a shopper, I want plural and singular queries to find the same products, so that "tomatoes" finds `TOMATO ROMA`.
18. As a shopper, I want stores ranked for my exact variant first, so that the comparison is like-for-like.
19. As a shopper, I want other variants in the same group listed below and tagged (e.g. "conventional"), so that I can see a cheaper alternative if I'm flexible.
20. As a shopper, I want each store's headline price to be its most recent price, so that I know where it's cheaper now.
21. As a shopper, I want the lowest-ever price at a store shown smaller underneath, so that I know which stores run sales.
22. As a shopper, I want to see how old a price is ("2 weeks ago"), so that I can judge how much to trust it.
23. As a shopper, I want stores ranked only against prices in the same unit basis (per kg, per L, per item), so that rankings are never apples-to-oranges.
24. As a shopper, I want total-only prices in a separate "can't compare" section, so that they're visible but not falsely ranked.
25. As a shopper, I want lb/oz/g prices converted to a common per-kg basis, so that stores using different weight units compare correctly.

### Location

26. As a shopper, I want the search page to request my location when it opens, so that I don't tap a button every time I'm in a store.
27. As a shopper, I want to enter a postal code instead if I decline location access, so that I can still filter by distance.
28. As a shopper, I want one radius (5 / 10 / 25 km) to filter both my prices and community prices, so that results are about stores I could actually go to.
29. As a shopper, I want results still sorted by price, so that the cheapest option is always first.
30. As a shopper, I want each card to say "x km away", so that I can weigh price against distance myself.
31. As a shopper, I want stores with unknown location shown in their own "distance unknown" group, so that a missing address never silently hides a cheaper store.
32. As a shopper, I want my location used only for the search request and not stored on the server, so that my movements aren't tracked.

### Shelf price

33. As a shopper, I want to enter the shelf price and unit in front of me (e.g. $5.49 / lb), so that each store result shows how it compares ("$0.50/lb cheaper at T&T").
34. As a shopper, I want to be told when the store I'm in is already the cheapest, so that I can just buy it.
35. As a shopper, I want the shelf price converted to the same unit basis as results, so that $/lb on a tag compares with $/kg history.

### Deals

36a. As a shopper, I want each result with a deal to show a small line with the deal ("Card 3 for $6.00") and the regular price, with what I actually paid highlighted, so that I can tell a sale from a normal price.
36b. As a shopper, I want a toggle to compare by unit price either as actually paid or at the regular price, so that a one-off multi-buy deal doesn't make a store look permanently cheaper.

### Fixing mistakes

36. As a shopper, I want a "move to another group" action on each search result, so that I can fix a wrong grouping where I notice it.
37. As a shopper, I want to move an item to a new group if none fits, so that I'm not forced into a wrong group.
38. As a shopper, I want that fix saved as my alias, so that future receipts with the same line are grouped correctly.

### Privacy and community

39. As a shopper, I want my product names and aliases visible only to me, so that what I buy privately stays private.
40. As a shopper, I want match suggestions on upload drawn only from my products and publicly shared ones, so that other users' private purchases never appear.
41. As a shopper who shares prices, I want my shared items to appear in others' community results under the shared group, so that community comparisons line up across users.
42. As a shopper, I want community prices kept as a separate section from my own prices, so that I always know whose data I'm looking at.
43. As a shopper, I want turning sharing off to hide all my previously shared items, so that I stay in control.

### Receipt files and account

44. As a shopper, I want the server to reference my upload by an id it issued, so that the client can't attach arbitrary file paths to a receipt.
45. As a shopper, I want abandoned uploads (never saved as a receipt) deleted after 24 hours, so that unused images don't pile up.
46. As a shopper, I want my receipt files deleted when I delete my account, so that nothing of mine is left behind.
47. As a shopper, I want account deletion to remove my local data before my login, so that a partial failure never leaves orphaned data behind a deleted login.

### Mobile

48. As a shopper on my phone, I want the search page laid out as cards rather than a wide table, so that it's readable in a grocery aisle.
49. As a shopper on my phone, I want a large search box at the top, so that I can search one-handed.

### Developer / process

50. As the developer, I want a single CI script used both locally by agents and by GitHub Actions on PRs, so that "passes locally" and "passes CI" mean the same thing.
51. As the developer, I want each slice's acceptance tests written and locked before implementation starts, so that agents can't weaken tests to pass.
52. As the developer, I want my real receipts tested end-to-end against expected items, groups and store/location data, so that I know extraction and grouping actually work.
53. As the developer, I want Gemini and geocoding responses recorded once and replayed in CI, so that I'm not calling paid APIs repeatedly and results are deterministic.
54. As the developer, I want an on-demand golden run against real Gemini, so that I can catch regressions when the prompt or model changes.
55. As the developer, I want to add new receipts with an expected file and record them with one command, so that the test corpus grows easily.

## Implementation Decisions

### Domain model

- **Product group** (new, shared catalog): a generic name such as "Ginger" or "Tomato Sauce". Not user-owned. Group names come from Gemini and carry no private information.
- **Product** (existing normalized product, becomes a variant): belongs to one group; has optional brand and a set of attributes (e.g. `organic`, size + size unit, variety). Products become **user-owned** — visible to their owner, and to others only through publicly shared receipt items.
- **Alias** (existing): becomes **per user** — uniqueness is (user, alias) rather than global. Aliases are written when a line is matched, corrected on upload, or moved from search.
- **Store** gains a chain name (defaults to the store name for independents) and remains user-owned. Branch identity = chain + geocoded location; two stores of the same chain within ~100 m are the same branch. With no printed address, geocode by store name (e.g. "Save-On-Foods UBC, Vancouver") and show the found address on the upload page for confirmation; only if that also fails, fall back to chain name only ("unknown branch").
- **Receipt item** keeps the price actually paid, and gains the **regular price** (before card/multi-buy discounts) and the **deal text** as printed. Deposits, recycling/environment fees, bag fees and points redemptions are not items.
- Schema changes are additive via the existing hand-written SQLite migration mechanism (no Alembic). Existing local data is **not** migrated: the local DB is wiped and reseeded, and the seed is updated to the new shape. Real receipts will be re-uploaded.

### Extraction

- The Gemini extraction prompt and structured output are extended with, per line: `group`, `brand`, `attributes`, and a confidence signal. Store-level output adds chain and address as today.
- A line is **flagged for review** when Gemini's confidence is low, or its group doesn't closely match an existing group, or it conflicts with one of the user's aliases.
- Existing user aliases take precedence over Gemini's group for a known receipt line.

### Search API (product-first)

- Step 1 — product search: query → list of the current user's matching products (plus publicly visible ones for community), with group, brand, attributes. Query matching normalises case, punctuation and simple plurals, and matches against product name, group name and the user's aliases.
- Step 2 — product price comparison: product id + optional location (lat/lng) + radius + optional shelf price (price, unit, optional text) → response with these sections:
  - **exact variant, ranked**: per store, headline = most recent price on a normalised unit basis; also lowest-ever price and its date, most-recent date, observations, distance km (when known).
  - **same-group variants, ranked**, tagged with their differing attributes.
  - **can't compare** (total-only prices, no quantity/unit).
  - **distance unknown** (stores without coordinates).
  - **community prices** as a separate result set (`is_public = true AND user_id != current user`), filtered by the same radius.
- Ranking: grouped by unit basis (per kg / per L / per item); within a basis, ascending by headline price. Sorting is always by price; distance is displayed, not sorted on.
- Radius filtering applies to both private and community results when a location is supplied. With no location, private results are unfiltered and community is empty (existing behaviour).
- Price basis: by default, unit prices are computed from the price actually paid (price ÷ quantity, so "2 @ $1.99, 2 for $2.99" is $1.50 each). A request flag switches ranking to the regular price instead. Each result carries both prices and the deal text so the page can show the deal line, the regular price, and highlight what was paid.
- Shelf price comparison: when supplied, each ranked store includes the difference vs the shelf price in the same unit basis, and the response indicates whether the shelf price is the cheapest.
- Location is a request parameter only; never persisted.
- The existing substring-based compare/search endpoints are retired in favour of the product-first endpoints; the old compare page is deleted.

### Re-grouping

- A "move item to group" operation takes a receipt item owned by the current user and a target group (existing or new name). It re-points the item's product, and records/updates the user's alias for that raw line so future receipts follow it.

### Receipt files and account deletion

- Upload returns a server-issued upload id; saving a receipt references that id, not a path. The server resolves the id to the file and verifies the uploader is the current user.
- Uploads not attached to a saved receipt within 24 hours are deleted.
- Account deletion deletes the user's files and local rows first, and the Supabase auth user last.

### Frontend

- Search page rebuilt mobile-first: large search box, product picker step (skipped on a single match), result cards (no wide table), sections as returned by the API, "x km away" on each card, structured shelf-price input (price + unit + optional text — designed so camera shelf-tag scanning can fill it later), "move to another group" per result.
- Deals: a "paid / regular" toggle for the unit-price comparison; results with a deal show a small line with the deal text and regular price, with the paid price highlighted.
- Location requested on page open; postal-code fallback; radius selector shared by both sections.
- Upload page shows uncertain lines expanded and flagged; confident lines collapsed but editable; group/brand/attributes visible and editable.
- All backend calls and types stay in the single API module.

### Delivery structure

- **Phase 0 (one agent, merged before any slice):** commit current WIP; make bare `pytest` work; add a single CI script and a GitHub Actions workflow that runs it on PRs; add Vitest + React Testing Library; schema/model changes + migrations; request/response schemas and matching frontend types with new endpoints stubbed (501); updated seed; record Gemini + geocoding fixtures for the receipt corpus; **write every slice's failing acceptance tests**, tagged by slice. Phase 0 test files are locked — CI fails if a slice modifies them.
- **Phase 1 slices (parallel, one worktree each):**
  1. Scan → grouped items (prompt, flagging, save with group/brand/attributes, upload page)
  2. Store branches (chain + branch matching, fallback)
  3. Privacy (per-user products/aliases, shared groups, filtered product list and suggestions)
  4. Product-first search + shelf price + mobile search page
  5. Move to another group — starts after 4 merges
  6. Receipt file handling + account deletion order
  7. Location-aware search (radius on both sections, distance on cards, unknown-distance group) — starts after 2 merges
- Merge gate: slice passes the CI script → PR opened → Claude reviews against this spec → developer gives final merge approval.

## Testing Decisions

### What makes a good test

- Tests assert external behaviour only: what a real receipt produces, what an endpoint returns, what a user sees on a page. They never call internal helpers (matching score, unit conversion, grouping heuristics) directly — those are covered through the seams below, so `main.py` can be restructured without breaking tests.
- Phase 0 tests encode this spec's decisions as acceptance criteria and are locked during Phase 1.

### Seams (highest first)

1. **Real receipt corpus (primary seam).** Each receipt image/PDF in the test receipt directory has an expected file describing the items, prices, groups, brand, attributes, and the store's chain, branch address and coordinates that the developer expects. A test uploads the real file through the HTTP API, saves it, and asserts the stored result matches the expectation.
   - **Replay tier (in CI script, every run):** Gemini and geocoding responses for each receipt are recorded once and committed; tests replay them. Deterministic and free.
   - **Golden tier (on demand, and as a PR check):** same tests against real Gemini/geocoding, requiring API keys. Comparison is tolerant where an LLM varies: group and store must match exactly, prices within $0.01, coordinates within ~100 m, item names fuzzy.
   - A record command re-captures responses for new or changed receipts. The developer adds receipts (particularly ones containing ginger variants, and multiple branches of one chain) and writes their expected groups.
   - Known required case: Kim's MART's `GingerAle, Canada Dry` must not land in the Ginger group.
2. **Backend HTTP API.** Endpoint behaviour (ranking, sections, radius, shelf comparison, re-grouping, privacy, file handling) is tested through the FastAPI test client with an in-memory DB, extending existing practice. The client fixture gains the ability to act as a second user, so privacy and community tests use real requests rather than hand-inserted rows. Search tests can build their data by saving the recorded receipts, tying them to seam 1.
3. **Frontend pages against a mocked API module.** Vitest + React Testing Library render the search and upload pages with the API module mocked; tests query by role and text (not CSS classes) — e.g. "can't compare" section present, "3.2 km away", "$0.50/lb cheaper at T&T", flagged lines expanded on upload.

### Prior art

- Existing API tests already use the in-memory test client with dependency overrides for DB and auth, and monkeypatch Gemini for upload tests.
- Existing expected-JSON files for three real receipts (Kim's MART and two others) are the starting point for the corpus; they need extending with group/brand/attributes and store chain/branch/coordinates.

## Out of Scope

- Camera / shelf-tag scanning (the shelf-price input is designed to accept it later).
- Barcode scanning.
- Estimated per-item weights to convert total-only prices to per-kg.
- A bulk "my products" management page.
- Chain-wide price views ("cheapest Save-On branch overall").
- Migrating or backfilling existing local data.
- Playwright end-to-end browser tests.
- Moving off SQLite or introducing Alembic.

## Further Notes

- Golden-tier tests need `GEMINI_API_KEY` and `GOOGLE_MAPS_API_KEY` available as GitHub Actions secrets.
- Users' search location is never stored server-side.
