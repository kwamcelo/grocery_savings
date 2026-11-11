"""Compare what the app extracted for a corpus receipt with its `_expected.json`.

Tolerances (from the spec): store/chain must match, prices within $0.01, coordinates
within ~100 m, item names fuzzy, a null date is tolerated when a note says so.

Expected files describe more than the app produces today (group, brand, attributes,
deals, chain/branch...). Those fields are listed in NOT_YET_PRODUCED and reported as
skipped, not failed. When a ticket makes the app produce a field, remove it from
NOT_YET_PRODUCED and add its check below; the golden tier then enforces it.
"""

import re
from dataclasses import dataclass, field
from difflib import SequenceMatcher

from app.services.geocoding import distance_km


PRICE_TOLERANCE = 0.01
COORDINATE_TOLERANCE_KM = 0.1
ITEM_NAME_SIMILARITY = 0.6
ADDRESS_SIMILARITY = 0.8

NOT_YET_PRODUCED = {
    "store.branch",
    # Attributes other than `organic` are checked loosely by nobody yet: their keys and
    # wording legitimately vary ("rosemary mint" vs "rosemary & mint").
    "item.attributes (other than organic)",
    # needs_review depends on the shared catalog (an empty golden-tier database flags every
    # line as a new group); the replay tier checks it with the catalog populated.
    "item.needs_review",
}


@dataclass
class Comparison:
    receipt: str
    mismatches: list[str] = field(default_factory=list)
    skipped: list[str] = field(default_factory=list)

    def report(self) -> str:
        lines = [f"{self.receipt}: {len(self.mismatches)} mismatch(es)"]
        lines += [f"  - {mismatch}" for mismatch in self.mismatches]
        if self.skipped:
            lines.append(f"  (not checked yet: {', '.join(sorted(set(self.skipped)))})")
        return "\n".join(lines)


def normalize(text: str | None) -> str:
    return re.sub(r"[^a-z0-9]+", " ", (text or "").lower()).strip()


def similarity(a: str | None, b: str | None) -> float:
    return SequenceMatcher(None, normalize(a), normalize(b)).ratio()


def compare_receipt(
    receipt: str,
    expected: dict,
    parsed: dict,
    geocode_query: str | None,
    coordinates: tuple[float, float] | None,
) -> Comparison:
    """`parsed` is the upload API's `parsed` object. `geocode_query` is the query the app
    makes for the extracted store (None when it has nothing to geocode) and `coordinates`
    what geocoding returned for it (None when no result)."""
    result = Comparison(receipt)
    result.skipped.extend(NOT_YET_PRODUCED)
    compare_store(expected, parsed, geocode_query, coordinates, result)
    compare_date(expected, parsed, result)
    compare_items(expected["items"], parsed["items"], result)
    return result


def compare_store(
    expected: dict,
    parsed: dict,
    geocode_query: str | None,
    coordinates: tuple[float, float] | None,
    result: Comparison,
) -> None:
    store = expected.get("store") or {}
    chain = store.get("chain") or expected["store_name"]
    # Spaces ignored so "NOFRILLS" matches chain "No Frills".
    actual_name = normalize(parsed["store_name"]).replace(" ", "")
    if (
        normalize(chain).replace(" ", "") not in actual_name
        and actual_name != normalize(expected["store_name"]).replace(" ", "")
    ):
        result.mismatches.append(
            f"store: expected chain {chain!r}, extracted {parsed['store_name']!r}"
        )

    expected_location = expected.get("store_location_text")
    if expected_location:
        if not address_matches(expected_location, parsed["store_location_text"]):
            result.mismatches.append(
                f"address: expected {expected_location!r}, extracted {parsed['store_location_text']!r}"
            )
    else:
        result.skipped.append("store.address (no printed address; store-name lookup not built yet)")

    if store.get("latitude") is None:
        return
    if geocode_query is None:
        result.skipped.append("store.coordinates (app produced no geocodable address)")
        return
    if coordinates is None:
        result.mismatches.append(f"coordinates: geocoding {geocode_query!r} returned no result")
        return
    off_km = distance_km(store["latitude"], store["longitude"], *coordinates)
    if off_km > COORDINATE_TOLERANCE_KM:
        result.mismatches.append(
            f"coordinates: {off_km * 1000:.0f} m from expected (tolerance "
            f"{COORDINATE_TOLERANCE_KM * 1000:.0f} m)"
        )


def address_matches(expected: str, actual: str | None) -> bool:
    """Similar overall, or the receipt printed only part of the address (e.g. the street
    line without city/postal code) and that part appears whole-word in the expected one."""
    if similarity(expected, actual) >= ADDRESS_SIMILARITY:
        return True
    actual_normalized = normalize(actual)
    return bool(actual_normalized) and re.search(
        rf"(^| ){re.escape(actual_normalized)}( |$)", normalize(expected)
    ) is not None


def compare_date(expected: dict, parsed: dict, result: Comparison) -> None:
    if parsed["purchased_at"] == expected["purchased_at"]:
        return
    null_tolerated = any("tolerate null" in note.lower() for note in expected.get("notes", []))
    if parsed["purchased_at"] is None and null_tolerated:
        return
    result.mismatches.append(
        f"date: expected {expected['purchased_at']}, extracted {parsed['purchased_at']}"
    )


def item_similarity(expected_item: dict, actual_item: dict) -> float:
    return max(
        similarity(expected_item["name"], actual_item["name"]),
        similarity(expected_item.get("source_line"), actual_item["name"]),
        similarity(expected_item.get("source_line"), actual_item.get("line")),
    )


def same_price(expected_item: dict, actual_item: dict) -> bool:
    return abs(actual_item["price"] - expected_item["price"]) <= PRICE_TOLERANCE + 1e-9


def compare_items(expected_items: list[dict], actual_items: list[dict], result: Comparison) -> None:
    """Pair expected and extracted items, then report differences.

    1. Pairs whose names are similar enough are matched, most similar first; a matched pair
       whose prices differ by more than the tolerance is a price mismatch.
    2. Remaining expected items are paired with a remaining extracted item at the same price
       (most similar name first); that pair is a name mismatch.
    3. Anything left over is a missing or unexpected item.
    """
    expected_left = list(range(len(expected_items)))
    actual_left = list(range(len(actual_items)))

    def pair_greedily(accept) -> list[tuple[int, int]]:
        candidates = sorted(
            (
                (item_similarity(expected_items[e], actual_items[a]), e, a)
                for e in expected_left
                for a in actual_left
                if accept(expected_items[e], actual_items[a])
            ),
            reverse=True,
        )
        pairs = []
        for _, e, a in candidates:
            if e in expected_left and a in actual_left:
                expected_left.remove(e)
                actual_left.remove(a)
                pairs.append((e, a))
        return pairs

    for e, a in pair_greedily(lambda exp, act: item_similarity(exp, act) >= ITEM_NAME_SIMILARITY):
        expected_item, actual = expected_items[e], actual_items[a]
        if not same_price(expected_item, actual):
            result.mismatches.append(
                f"item price: {expected_item['name']!r} expected ${expected_item['price']:.2f}, "
                f"extracted {actual['name']!r} at ${actual['price']:.2f}"
            )
        compare_item_details(expected_item, actual, result)

    for e, a in pair_greedily(same_price):
        expected_item, actual = expected_items[e], actual_items[a]
        result.mismatches.append(
            f"item name: expected {expected_item['name']!r} "
            f"(line {expected_item.get('source_line')!r}), extracted {actual['name']!r} "
            f"at ${actual['price']:.2f}"
        )
        compare_item_details(expected_item, actual, result)

    for e in expected_left:
        expected_item = expected_items[e]
        result.mismatches.append(
            f"item missing: {expected_item['name']!r} at ${expected_item['price']:.2f}"
        )
    for a in actual_left:
        actual = actual_items[a]
        result.mismatches.append(f"unexpected item: {actual['name']!r} at ${actual['price']:.2f}")


def is_organic(attributes: dict | None) -> bool:
    value = (attributes or {}).get("organic")
    return value is True or str(value).lower() == "true"


def compare_item_details(expected_item: dict, actual: dict, result: Comparison) -> None:
    """Group (exact, case/punctuation-insensitive), brand, organic, deal and regular price."""
    if "group" not in expected_item:
        return
    label = repr(expected_item["name"])
    if normalize(actual.get("group")) != normalize(expected_item["group"]):
        result.mismatches.append(
            f"item group: {label} expected {expected_item['group']!r}, extracted {actual.get('group')!r}"
        )
    if normalize(actual.get("brand")) != normalize(expected_item.get("brand")):
        result.mismatches.append(
            f"item brand: {label} expected {expected_item.get('brand')!r}, extracted {actual.get('brand')!r}"
        )
    if is_organic(actual.get("attributes")) != is_organic(expected_item.get("attributes")):
        result.mismatches.append(f"item organic: {label} expected {is_organic(expected_item.get('attributes'))}")
    if bool(actual.get("deal")) != bool(expected_item.get("deal")):
        result.mismatches.append(
            f"item deal: {label} expected {expected_item.get('deal')!r}, extracted {actual.get('deal')!r}"
        )
    expected_regular = expected_item.get("regular_price")
    actual_regular = actual.get("regular_price")
    if actual_regular is None:
        actual_regular = actual["price"]
    if expected_regular is not None and abs(actual_regular - expected_regular) > PRICE_TOLERANCE + 1e-9:
        result.mismatches.append(
            f"item regular price: {label} expected ${expected_regular:.2f}, extracted ${actual_regular:.2f}"
        )
