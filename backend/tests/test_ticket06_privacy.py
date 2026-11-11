"""#6 Privacy: private products and aliases, shared groups. Locked acceptance tests.

Two real users through the API (`act_as`): user A is the default test user, user B is
OTHER_USER_ID. The community tests use the product-first search endpoint (#7) too, so they
pass once both #6 and #7 have landed.

Expected-failure ids live in tests/expected_failures.txt (see CLAUDE.md).
"""

import pytest
from fastapi.testclient import TestClient

from tests.acceptance_support import (
    KIMS_MART,
    at_store,
    close,
    compare_prices,
    find_product,
    norm,
    save_expected,
    save_receipt,
    search_products,
    upload,
)
from tests.conftest import OTHER_USER_ID


pytestmark = pytest.mark.ticket(6)

SECRET_LINE = "GingerAle, Canada Dry 355ml 1.29"


def private_receipt(item_name: str = "GingerAle, Canada Dry", source_line: str = SECRET_LINE) -> dict:
    return {
        "store_name": "Kim's Mart",
        "store_location_text": None,
        "purchased_at": "2026-05-01",
        "items": [{"name": item_name, "price": 1.29, "source_line": source_line}],
    }


def my_products(client: TestClient) -> list[dict]:
    response = client.get("/products")
    assert response.status_code == 200, response.text
    return response.json()


def test_product_list_shows_only_my_products_and_aliases(client: TestClient, act_as) -> None:
    save_receipt(client, private_receipt("Truffle Reserve Oil", "TRFL RSRV OIL 39.99"))
    a_products = my_products(client)
    assert any(norm(p["name"]) == "truffle reserve oil" for p in a_products)

    with act_as(OTHER_USER_ID):
        b_products = my_products(client)

    b_names = {norm(p["name"]) for p in b_products}
    b_aliases = {norm(alias["alias"]) for p in b_products for alias in p["aliases"]}
    assert "truffle reserve oil" not in b_names
    assert "trfl rsrv oil 39 99" not in b_aliases
    assert not {p["id"] for p in a_products} & {p["id"] for p in b_products}


def test_upload_suggestions_never_offer_another_users_private_products(client: TestClient, act_as) -> None:
    save_receipt(client, private_receipt())
    a_product_ids = {p["id"] for p in my_products(client)}

    with act_as(OTHER_USER_ID):
        items = upload(client, "IMG_4255")["parsed"]["items"]

    suggested = {
        item["normalization_suggestion"]["product_id"]
        for item in items
        if item.get("normalization_suggestion")
    }
    assert not suggested & a_product_ids


def test_my_saved_line_never_lands_in_another_users_product(client: TestClient, act_as) -> None:
    save_receipt(client, private_receipt())
    a_product_ids = {p["id"] for p in my_products(client)}

    with act_as(OTHER_USER_ID):
        receipt = save_receipt(client, private_receipt())
        b_product_ids = {p["id"] for p in my_products(client)}

    item = receipt["items"][0]
    assert item["normalized_product_id"] not in a_product_ids
    assert item["normalized_product_id"] in b_product_ids


def test_another_users_alias_does_not_group_my_line(client: TestClient, act_as) -> None:
    """A corrected A's line into group "Soda"; B's identical line follows B's own choice."""
    save_receipt(client, private_receipt() | {
        "items": [{"name": "GingerAle, Canada Dry", "price": 1.29, "source_line": SECRET_LINE, "group": "Soda"}],
    })

    with act_as(OTHER_USER_ID):
        receipt = save_receipt(client, private_receipt() | {
            "items": [{"name": "GingerAle, Canada Dry", "price": 1.29, "source_line": SECRET_LINE, "group": "Ginger Ale"}],
        })
        later = save_receipt(client, private_receipt())

    assert norm(receipt["items"][0]["group_name"]) == "ginger ale"
    assert norm(later["items"][0]["group_name"]) == "ginger ale"


def test_step_one_search_never_returns_another_users_private_products(client: TestClient, act_as) -> None:
    save_expected(client, "IMG_4255")

    with act_as(OTHER_USER_ID):
        assert search_products(client, "ginger") == []


def share_and_save_kims_ginger(client: TestClient) -> None:
    assert client.patch("/account/sharing", json={"share_prices_publicly": True}).status_code == 200
    save_expected(client, "IMG_4255")


def b_ginger_comparison(client: TestClient) -> dict:
    save_expected(client, "IMG_5274")
    ginger = find_product(client, "ginger", group="Ginger", organic=False)
    assert ginger["is_own"] is True
    return compare_prices(client, ginger["product_id"], lat=KIMS_MART[0], lng=KIMS_MART[1], radius_km=25)


def test_shared_items_appear_in_others_community_results_under_the_shared_group(
    client: TestClient, act_as
) -> None:
    share_and_save_kims_ginger(client)

    with act_as(OTHER_USER_ID):
        comparison = b_ginger_comparison(client)

    community = at_store(comparison["community"], "Kim's Mart")
    assert len(community) == 1
    assert norm(community[0]["group_name"]) == "ginger"
    assert close(community[0]["headline_unit_price"], 1.99 / 0.453592)
    # Community prices are a separate section, never merged into B's own.
    assert not at_store(comparison["exact"] + comparison["same_group"], "Kim's Mart")


def test_turning_sharing_off_hides_my_items_from_others_again(client: TestClient, act_as) -> None:
    share_and_save_kims_ginger(client)
    assert client.patch("/account/sharing", json={"share_prices_publicly": False}).status_code == 200

    with act_as(OTHER_USER_ID):
        comparison = b_ginger_comparison(client)

    assert comparison["community"] == []


def test_my_own_shared_items_are_not_community_results_for_me(client: TestClient) -> None:
    share_and_save_kims_ginger(client)
    ginger = find_product(client, "ginger", group="Ginger", organic=False)

    comparison = compare_prices(client, ginger["product_id"], lat=KIMS_MART[0], lng=KIMS_MART[1], radius_km=25)

    assert comparison["community"] == []
    assert at_store(comparison["exact"], "Kim's Mart")
