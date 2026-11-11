"""#7 Product-first search (core). Locked acceptance tests.

Data comes from the corpus `_expected.json` files saved through the API
(`save_expected`), so these tests don't depend on extraction quality.

Step 1: GET /search/products?q=  -> the user's products (variants) matching q.
Step 2: GET /search/products/{id}/prices -> stores ranked for that variant.

Expected-failure ids live in tests/expected_failures.txt (see CLAUDE.md).
"""

import pytest
from fastapi.testclient import TestClient

from tests.acceptance_support import (
    all_entries,
    assert_ranked,
    at_store,
    close,
    compare_prices,
    expected,
    find_product,
    norm,
    save_expected,
    save_receipt,
    search_products,
    the_entry_at,
)
from tests.conftest import OTHER_USER_ID


pytestmark = pytest.mark.ticket(7)

LB = 0.453592
WEIGHED_TOLERANCE = 0.03  # $/kg: line totals are rounded to the cent


def assert_sections_ranked(comparison: dict) -> None:
    assert_ranked(comparison["exact"])
    assert_ranked(comparison["same_group"])


# ---------------------------------------------------------------- step 1


@pytest.mark.parametrize(
    "query", ["tomatoes", "tomato", "TOMATO!", "Tomatoes on the vine"], ids=lambda q: q.replace(" ", "_")
)
def test_plural_singular_case_and_punctuation_find_the_same_product(client: TestClient, query: str) -> None:
    save_expected(client, "IMG_5274")

    product = find_product(client, query, group="Tomatoes", organic=False)

    assert "vine" in norm(product["name"])


def test_product_search_matches_my_aliases(client: TestClient) -> None:
    """IMG_5274 prints "JPN SWT YAM"; the product is Japanese Sweet Potato."""
    save_expected(client, "IMG_5274")

    product = find_product(client, "swt yam", group="Sweet Potato")

    assert "japanese" in norm(product["name"]) or "japanese" in norm(str(product["attributes"]))


def test_product_search_lists_each_variant_once_with_group_brand_and_attributes(client: TestClient) -> None:
    save_expected(client, "IMG_5274")
    save_expected(client, "IMG_5467")
    save_expected(client, "IMG_5468")

    tomatoes = [p for p in search_products(client, "tomatoes") if norm(p["group_name"]) == "tomatoes"]

    assert len(tomatoes) == 2  # No Frills on-the-vine (two receipts, one variant) + organic
    assert sorted(bool(p["attributes"].get("organic")) for p in tomatoes) == [False, True]
    assert all(p["is_own"] for p in tomatoes)


def test_a_query_with_one_matching_product_returns_just_that_product(client: TestClient) -> None:
    save_expected(client, "IMG_4254")

    products = search_products(client, "cream soda")

    assert len(products) == 1
    assert norm(products[0]["brand"]) == "kobe"


def test_product_search_only_returns_my_products(client: TestClient, act_as) -> None:
    save_expected(client, "IMG_4255")
    with act_as(OTHER_USER_ID):
        assert search_products(client, "ginger") == []


def test_prices_for_another_users_product_are_not_found(client: TestClient, act_as) -> None:
    save_expected(client, "IMG_4255")
    ginger = find_product(client, "ginger", group="Ginger")

    with act_as(OTHER_USER_ID):
        response = client.get(f"/search/products/{ginger['product_id']}/prices")

    assert response.status_code == 404


# ---------------------------------------------------------------- step 2


def test_ginger_per_lb_and_per_kg_are_compared_per_kg(client: TestClient) -> None:
    """Kim's Mart $1.99/lb (IMG_4255) vs No Frills Alma $4.37/kg (IMG_5274)."""
    save_expected(client, "IMG_4255")
    save_expected(client, "IMG_5274")
    ginger = find_product(client, "ginger", group="Ginger", organic=False)

    comparison = compare_prices(client, ginger["product_id"])

    kims = the_entry_at(comparison["exact"], "Kim's Mart")
    no_frills = the_entry_at(comparison["exact"], "No Frills")
    assert kims["unit_basis"] == no_frills["unit_basis"] == "kg"
    assert close(kims["headline_unit_price"], 1.99 / LB, WEIGHED_TOLERANCE)
    assert close(no_frills["headline_unit_price"], 4.37, WEIGHED_TOLERANCE)
    assert [e["store_id"] for e in comparison["exact"]] == [no_frills["store_id"], kims["store_id"]]
    assert_sections_ranked(comparison)


def test_headline_price_is_the_most_recent_purchase_not_the_lowest(client: TestClient) -> None:
    save_expected(client, "IMG_4255")
    save_expected(client, "IMG_5274")  # No Frills ginger 2026-09-14 at $4.37/kg
    newer = expected("IMG_5274")
    save_receipt(client, {
        "store_name": newer["store_name"],
        "store_chain": newer["store"]["chain"],
        "store_location_text": newer["store_location_text"],
        "store_lookup": {
            "address": newer["store"]["address"],
            "latitude": newer["store"]["latitude"],
            "longitude": newer["store"]["longitude"],
            "source": "address",
        },
        "purchased_at": "2026-11-01",
        "items": [{
            "name": "Ginger Root", "source_line": "GINGER ROOT 0.100 kg @ $5.20/kg",
            "quantity": "0.1", "unit": "kg", "unit_price": 5.20, "unit_price_unit": "kg",
            "price": 0.52, "group": "Ginger", "attributes": {"organic": False},
        }],
    })
    ginger = find_product(client, "ginger", group="Ginger", organic=False)

    comparison = compare_prices(client, ginger["product_id"])

    no_frills = the_entry_at(comparison["exact"], "No Frills")
    assert close(no_frills["headline_unit_price"], 5.20, WEIGHED_TOLERANCE)
    assert no_frills["most_recent"]["purchased_at"] == "2026-11-01"
    assert close(no_frills["lowest_unit_price"], 4.37, WEIGHED_TOLERANCE)
    assert no_frills["lowest_purchased_at"] == "2026-09-14"
    assert no_frills["observations"] == 2
    # Ranked by the headline: Kim's ($4.39/kg) is now cheaper than No Frills ($5.20/kg).
    assert at_store(comparison["exact"][:1], "Kim's Mart")


def test_tomatoes_find_on_the_vine_with_organic_save_on_as_a_tagged_variant(client: TestClient) -> None:
    save_expected(client, "IMG_5274")
    save_expected(client, "IMG_5467")
    save_expected(client, "IMG_5468")
    on_the_vine = find_product(client, "tomatoes", group="Tomatoes", organic=False)

    comparison = compare_prices(client, on_the_vine["product_id"])

    no_frills = the_entry_at(comparison["exact"], "No Frills")
    assert no_frills["unit_basis"] == "kg"
    assert close(no_frills["headline_unit_price"], 5.47, WEIGHED_TOLERANCE)
    assert not at_store(comparison["exact"], "Save-On-Foods")
    organic = the_entry_at(comparison["same_group"], "Save-On-Foods")
    assert "organic" in [norm(tag) for tag in organic["tags"]]
    assert close(organic["headline_unit_price"], 13.21, WEIGHED_TOLERANCE)
    assert_sections_ranked(comparison)


def test_conventional_variant_is_tagged_when_viewing_the_organic_one(client: TestClient) -> None:
    save_expected(client, "IMG_5274")
    save_expected(client, "IMG_5468")
    organic = find_product(client, "tomatoes", group="Tomatoes", organic=True)

    comparison = compare_prices(client, organic["product_id"])

    assert the_entry_at(comparison["exact"], "Save-On-Foods")
    conventional = the_entry_at(comparison["same_group"], "No Frills")
    assert "conventional" in [norm(tag) for tag in conventional["tags"]]


def test_total_only_prices_appear_only_in_cant_compare(client: TestClient) -> None:
    """Lean ground beef: Save-On "2 @ 9.50" is per item; No Frills prints only totals."""
    save_expected(client, "IMG_4608")
    save_expected(client, "IMG_5274")
    save_expected(client, "IMG_5467")
    beef = find_product(client, "ground beef", group="Ground Beef")

    comparison = compare_prices(client, beef["product_id"])

    save_on = the_entry_at(comparison["exact"], "Save-On-Foods")
    assert save_on["unit_basis"] == "item"
    assert close(save_on["headline_unit_price"], 9.50)
    assert not at_store(comparison["exact"] + comparison["same_group"], "No Frills")
    no_frills = the_entry_at(comparison["cant_compare"], "No Frills")
    assert no_frills["headline_unit_price"] is None
    assert no_frills["unit_basis"] is None
    assert close(no_frills["most_recent"]["price"], 22.72)
    assert not at_store(comparison["cant_compare"], "Save-On-Foods")


def test_a_product_with_only_total_prices_has_no_ranked_stores(client: TestClient) -> None:
    save_expected(client, "IMG_5274")
    save_expected(client, "IMG_5467")
    thighs = find_product(client, "chicken thighs", group="Chicken Thighs")

    comparison = compare_prices(client, thighs["product_id"])

    assert comparison["exact"] == []
    assert the_entry_at(comparison["cant_compare"], "No Frills")["observations"] == 4


def test_multi_buy_ranks_at_paid_price_per_unit_by_default(client: TestClient) -> None:
    """KOBE Melon Cream Soda: 2 @ $1.99, 2 for $2.99 -> $1.50 each as paid."""
    save_expected(client, "IMG_4254")
    soda = find_product(client, "cream soda", group="Cream Soda")

    comparison = compare_prices(client, soda["product_id"])

    assert comparison["price_basis"] == "paid"
    kims = the_entry_at(comparison["exact"], "Kim's Mart")
    assert kims["unit_basis"] == "item"
    assert close(kims["headline_unit_price"], 1.495)
    assert close(kims["paid_unit_price"], 1.495)


def test_without_a_location_results_are_unfiltered_and_community_is_empty(client: TestClient) -> None:
    for name in ("IMG_4254", "IMG_4257", "IMG_4608", "IMG_5274"):
        save_expected(client, name)
    cucumber = find_product(client, "cucumber", group="Cucumber", brand=None)

    comparison = compare_prices(client, cucumber["product_id"])

    assert comparison["location_applied"] is False
    assert {norm(e["chain"]) for e in comparison["exact"]} >= {"kim s mart", "city avenue market", "save on foods"}
    assert comparison["distance_unknown"] == []
    assert comparison["community"] == []
    assert all(entry["distance_km"] is None for entry in all_entries(comparison))


def test_the_old_substring_compare_and_search_endpoints_are_gone(client: TestClient) -> None:
    save_expected(client, "IMG_4255")

    assert client.get("/items/compare", params={"name": "ginger"}).status_code == 404
    assert client.get("/items/search", params={"q": "ginger"}).status_code == 404
