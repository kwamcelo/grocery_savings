"""Helpers for the locked acceptance tests (tests/test_ticketNN_*.py). Locked too.

Everything here goes through the spec's seams: the HTTP API (via the `client` fixture),
the receipt corpus (test_receipts/ + replayed recordings), and the geocoding boundary.
Nothing calls the app's internal helpers.

Two ways to get corpus data into the app:
- `upload()` + `save_preview()`: the real flow. Upload the receipt image (Gemini replayed
  from tests/recordings/), then save what the preview returned, as the upload page would.
  Depends on what extraction produces, so it's used by the extraction/store tickets.
- `save_expected()`: save the developer's `_expected.json` content directly (group,
  brand, attributes, deals, and the expected store location as a confirmed lookup). Used
  by the search tickets so they don't depend on extraction quality.
"""

import math
import re
from difflib import SequenceMatcher

import pytest
from fastapi.testclient import TestClient

from tests import recordings
from tests.corpus import CorpusReceipt, corpus_receipts


RECEIPTS: dict[str, CorpusReceipt] = {receipt.name: receipt for receipt in corpus_receipts()}

PRICE_TOLERANCE = 0.011
BRANCH_RADIUS_KM = 0.1
KIMS_MART = (49.2626876, -123.0924045)


def expected(name: str) -> dict:
    return RECEIPTS[name].expected


# ---------------------------------------------------------------- text helpers


def norm(text: str | None) -> str:
    """Case/punctuation-insensitive form: "Kim's MART" -> "kim s mart"."""
    return re.sub(r"[^a-z0-9]+", " ", (text or "").lower()).strip()


def squash(text: str | None) -> str:
    """norm() without spaces: "NOFRILLS" and "No Frills" -> "nofrills"."""
    return norm(text).replace(" ", "")


def similarity(a: str | None, b: str | None) -> float:
    return SequenceMatcher(None, norm(a), norm(b)).ratio()


def close(a: float | None, b: float | None, tolerance: float = PRICE_TOLERANCE) -> bool:
    return a is not None and b is not None and abs(a - b) <= tolerance


def km_between(lat1: float, lng1: float, lat2: float, lng2: float) -> float:
    radius = 6371.0
    phi1, phi2 = math.radians(lat1), math.radians(lat2)
    dphi, dlmb = math.radians(lat2 - lat1), math.radians(lng2 - lng1)
    a = math.sin(dphi / 2) ** 2 + math.cos(phi1) * math.cos(phi2) * math.sin(dlmb / 2) ** 2
    return radius * 2 * math.atan2(math.sqrt(a), math.sqrt(1 - a))


def is_organic(attributes: dict | None) -> bool:
    value = (attributes or {}).get("organic")
    return value is True or str(value).lower() == "true"


# ---------------------------------------------------------------- upload + save


def upload(client: TestClient, name: str) -> dict:
    """POST the corpus receipt's file to /receipts/upload; the whole preview response."""
    receipt = RECEIPTS[name]
    response = client.post(
        "/receipts/upload",
        files={"file": (receipt.path.name, receipt.file_bytes, receipt.mime_type)},
    )
    assert response.status_code == 200, response.text
    return response.json()


def preview_save_payload(preview: dict, item_edits: dict[int, dict] | None = None) -> dict:
    """What the upload page sends when the user saves the preview unchanged (plus edits)."""
    parsed = preview["parsed"]
    items = []
    for index, item in enumerate(parsed["items"]):
        entry = {
            "name": item["name"],
            "price": item["price"],
            "quantity": item.get("quantity"),
            "unit": item.get("unit"),
            "unit_price": item.get("unit_price"),
            "unit_price_unit": item.get("unit_price_unit"),
            "source_line": item.get("line"),
            "group": item.get("group"),
            "brand": item.get("brand"),
            "attributes": item.get("attributes") or {},
            "regular_price": item.get("regular_price"),
            "deal": item.get("deal"),
        }
        entry.update((item_edits or {}).get(index, {}))
        items.append(entry)
    return {
        "store_name": parsed["store_name"],
        "store_chain": parsed.get("store_chain"),
        "store_branch": parsed.get("store_branch"),
        "store_location_text": parsed.get("store_location_text"),
        "store_lookup": parsed.get("store_lookup"),
        "purchased_at": parsed.get("purchased_at"),
        "upload_id": preview.get("upload_id"),
        "original_filename": preview.get("original_filename"),
        "raw_text": preview.get("extracted_text") or "",
        "items": items,
    }


def save_preview(client: TestClient, preview: dict, item_edits: dict[int, dict] | None = None) -> dict:
    response = client.post("/receipts", json=preview_save_payload(preview, item_edits))
    assert response.status_code == 200, response.text
    return response.json()


def upload_and_save(client: TestClient, name: str) -> tuple[dict, dict]:
    preview = upload(client, name)
    return preview, save_preview(client, preview)


def expected_item_payload(item: dict) -> dict:
    return {
        "name": item["name"],
        "price": item["price"],
        "quantity": item.get("quantity"),
        "unit": item.get("unit"),
        "unit_price": item.get("unit_price"),
        "unit_price_unit": item.get("unit_price_unit"),
        "source_line": item.get("source_line"),
        "group": item.get("group"),
        "brand": item.get("brand"),
        "attributes": item.get("attributes") or {},
        "regular_price": item.get("regular_price"),
        "deal": item.get("deal"),
    }


def expected_save_payload(
    name: str,
    *,
    with_location: bool = True,
    keep=lambda item: True,
    edit=lambda item: item,
    purchased_at: str | None = "expected",
) -> dict:
    """A save request built from `<name>_expected.json`.

    With `with_location`, the expected store address/coordinates are sent as the
    confirmed store lookup (as if the user confirmed the upload page's lookup).
    `keep` filters items; `edit` rewrites an item payload.
    """
    data = expected(name)
    store = data.get("store") or {}
    lookup = None
    if with_location and store.get("latitude") is not None:
        lookup = {
            "address": store.get("address"),
            "latitude": store["latitude"],
            "longitude": store["longitude"],
            "source": "address" if data.get("store_location_text") else "name",
        }
    return {
        "store_name": data["store_name"],
        "store_chain": store.get("chain"),
        "store_branch": store.get("branch"),
        "store_location_text": data.get("store_location_text"),
        "store_lookup": lookup,
        "purchased_at": data["purchased_at"] if purchased_at == "expected" else purchased_at,
        "raw_text": "",
        "items": [edit(expected_item_payload(item)) for item in data["items"] if keep(item)],
    }


def save_expected(client: TestClient, name: str, **options) -> dict:
    response = client.post("/receipts", json=expected_save_payload(name, **options))
    assert response.status_code == 200, response.text
    return response.json()


def save_receipt(client: TestClient, payload: dict) -> dict:
    response = client.post("/receipts", json=payload)
    assert response.status_code == 200, response.text
    return response.json()


CATALOG_USER = "catalog-user"


def populate_catalog(client: TestClient, act_as, exclude_groups: tuple[str, ...] = ()) -> None:
    """Make the shared group catalog know every expected corpus group (except
    `exclude_groups`), by saving the corpus as a separate, private user."""
    excluded = {norm(group) for group in exclude_groups}
    with act_as(CATALOG_USER):
        for name in RECEIPTS:
            payload = expected_save_payload(name, keep=lambda item: norm(item["group"]) not in excluded)
            if payload["items"]:
                save_receipt(client, payload)


# ---------------------------------------------------------------- pairing extracted lines


def item_similarity(expected_item: dict, parsed_item: dict) -> float:
    return max(
        similarity(expected_item["name"], parsed_item.get("name")),
        similarity(expected_item.get("source_line"), parsed_item.get("name")),
        similarity(expected_item.get("source_line"), parsed_item.get("line")),
    )


def pair_items(expected_items: list[dict], parsed_items: list[dict]) -> tuple[list[tuple[dict, dict]], list[dict], list[dict]]:
    """Pair expected and extracted lines: similar names first (most similar first), then
    leftovers at the same price. Returns (pairs, unpaired expected, unpaired extracted)."""
    expected_left = list(range(len(expected_items)))
    parsed_left = list(range(len(parsed_items)))
    pairs: list[tuple[int, int]] = []

    def pair_greedily(accept) -> None:
        candidates = sorted(
            (
                (item_similarity(expected_items[e], parsed_items[p]), e, p)
                for e in expected_left
                for p in parsed_left
                if accept(expected_items[e], parsed_items[p])
            ),
            reverse=True,
        )
        for _, e, p in candidates:
            if e in expected_left and p in parsed_left:
                expected_left.remove(e)
                parsed_left.remove(p)
                pairs.append((e, p))

    pair_greedily(lambda exp, act: item_similarity(exp, act) >= 0.6)
    pair_greedily(lambda exp, act: close(exp["price"], act.get("price")))
    return (
        [(expected_items[e], parsed_items[p]) for e, p in pairs],
        [expected_items[e] for e in expected_left],
        [parsed_items[p] for p in parsed_left],
    )


def parsed_line_for(parsed_items: list[dict], pattern: str) -> dict:
    """The single extracted line whose name or printed line matches `pattern` (regex)."""
    matches = [
        item
        for item in parsed_items
        if re.search(pattern, f"{item.get('name')} {item.get('line')}", re.IGNORECASE)
    ]
    assert len(matches) == 1, f"expected one line matching {pattern!r}, got {[m['name'] for m in matches]}"
    return matches[0]


# ---------------------------------------------------------------- product-first search


def search_products(client: TestClient, query: str) -> list[dict]:
    response = client.get("/search/products", params={"q": query})
    assert response.status_code == 200, response.text
    return response.json()["products"]


def find_product(
    client: TestClient,
    query: str,
    *,
    group: str,
    organic: bool | None = None,
    brand: str | None = "any",
    own: bool = True,
) -> dict:
    """The one product candidate for `query` in `group` (optionally organic / brand).
    Only the user's own products unless `own=False`."""
    candidates = [
        product
        for product in search_products(client, query)
        if norm(product["group_name"]) == norm(group)
        and (not own or product["is_own"])
        and (organic is None or is_organic(product.get("attributes")) == organic)
        and (brand == "any" or norm(product.get("brand")) == norm(brand))
    ]
    assert len(candidates) == 1, f"{query!r}: expected one {group!r} product, got {candidates}"
    return candidates[0]


def compare_prices(client: TestClient, product_id: int, **params) -> dict:
    response = client.get(
        f"/search/products/{product_id}/prices",
        params={key: value for key, value in params.items() if value is not None},
    )
    assert response.status_code == 200, response.text
    return response.json()


def store_text(entry: dict) -> str:
    return " ".join(str(entry.get(key) or "") for key in ("store_name", "chain", "branch"))


def at_store(entries: list[dict], store: str) -> list[dict]:
    """Entries whose store name/chain/branch contains `store` (spaces/punctuation ignored)."""
    return [entry for entry in entries if squash(store) in squash(store_text(entry))]


def the_entry_at(entries: list[dict], store: str) -> dict:
    found = at_store(entries, store)
    assert len(found) == 1, f"expected one entry at {store!r}, got {[store_text(e) for e in entries]}"
    return found[0]


def all_entries(comparison: dict) -> list[dict]:
    return [
        entry
        for section in ("exact", "same_group", "cant_compare", "distance_unknown", "community")
        for entry in comparison[section]
    ]


def assert_ranked(entries: list[dict]) -> None:
    """Ranked sections: grouped by unit basis, ascending headline price within a basis."""
    seen_bases: list[str] = []
    for entry in entries:
        assert entry["unit_basis"] is not None and entry["headline_unit_price"] is not None, entry
        if not seen_bases or seen_bases[-1] != entry["unit_basis"]:
            assert entry["unit_basis"] not in seen_bases, "unit bases are interleaved"
            seen_bases.append(entry["unit_basis"])
    for basis in seen_bases:
        prices = [e["headline_unit_price"] for e in entries if e["unit_basis"] == basis]
        assert prices == sorted(prices), f"{basis}: not sorted by price: {prices}"


# ---------------------------------------------------------------- geocoding boundary


def geocode_misses(monkeypatch: pytest.MonkeyPatch, *needles: str) -> list[str]:
    """Geocoding finds nothing for queries containing any of `needles` (case-insensitive);
    everything else replays as usual. Returns the list of queries seen."""
    from app.services import geocoding

    seen: list[str] = []

    def payload(address: str, api_key: str = "") -> dict:
        seen.append(address)
        if any(needle.lower() in address.lower() for needle in needles):
            return {"status": "ZERO_RESULTS", "results": []}
        return recordings.replay_geocode_payload(address, api_key)

    def geocode(address: str):
        if not address.strip():
            return None
        return geocoding.geocode_result_from_payload(payload(address))

    monkeypatch.setattr("app.services.geocoding.request_geocode_payload", payload)
    monkeypatch.setattr("app.services.geocoding.geocode_address", geocode)
    monkeypatch.setattr("app.main.geocode_address", geocode, raising=False)
    return seen
