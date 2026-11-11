"""#10 Move to another group. Locked acceptance tests.

Scenario: Kim's Mart's "GingerAle, Canada Dry" was saved under Ginger (the mistake the
spec calls out); the user fixes it from the ginger search results.

Expected-failure ids live in tests/expected_failures.txt (see CLAUDE.md).
"""

import pytest
from fastapi.testclient import TestClient

from tests.acceptance_support import (
    at_store,
    compare_prices,
    find_product,
    norm,
    save_expected,
    save_receipt,
)
from tests.conftest import OTHER_USER_ID


pytestmark = pytest.mark.ticket(10)

GINGER_ALE_LINE = "GingerAle, Canada Dry 355ml 1.29"


def save_kims_with_ginger_ale_misgrouped(client: TestClient) -> dict:
    def misgroup(item: dict) -> dict:
        return item | {"group": "Ginger"} if item["source_line"] == GINGER_ALE_LINE else item

    receipt = save_expected(client, "IMG_4255", edit=misgroup)
    save_expected(client, "IMG_5274")
    [ginger_ale] = [i for i in receipt["items"] if i["source_line"] == GINGER_ALE_LINE]
    assert norm(ginger_ale["group_name"]) == "ginger"
    return ginger_ale


def ginger_comparison(client: TestClient) -> dict:
    ginger = find_product(client, "ginger", group="Ginger", brand=None)
    return compare_prices(client, ginger["product_id"])


def canada_dry(entries: list[dict]) -> list[dict]:
    return [entry for entry in entries if norm(entry.get("brand")) == "canada dry"]


def move(client: TestClient, item_id: int, **body):
    return client.post(f"/items/{item_id}/group", json=body)


def test_the_misgrouped_item_is_offered_for_moving_in_the_search_results(client: TestClient) -> None:
    item = save_kims_with_ginger_ale_misgrouped(client)

    [entry] = canada_dry(ginger_comparison(client)["same_group"])

    assert item["id"] in entry["item_ids"]
    assert entry["most_recent"]["item_id"] == item["id"]


def test_moving_to_a_new_group_moves_it_between_results(client: TestClient) -> None:
    item = save_kims_with_ginger_ale_misgrouped(client)

    response = move(client, item["id"], new_group_name="Ginger Ale")

    assert response.status_code == 200, response.text
    moved = response.json()
    assert moved["item_id"] == item["id"]
    assert norm(moved["group_name"]) == "ginger ale"
    comparison = ginger_comparison(client)
    assert canada_dry(comparison["exact"] + comparison["same_group"] + comparison["cant_compare"]) == []
    ginger_ale = find_product(client, "ginger ale", group="Ginger Ale")
    assert ginger_ale["product_id"] == moved["product_id"]
    assert at_store(compare_prices(client, ginger_ale["product_id"])["exact"], "Kim's Mart")


def test_moving_to_an_existing_group(client: TestClient) -> None:
    item = save_kims_with_ginger_ale_misgrouped(client)
    save_expected(client, "IMG_4254")  # Cream Soda
    groups = client.get("/groups", params={"q": "soda"})
    assert groups.status_code == 200, groups.text
    [cream_soda] = [g for g in groups.json() if norm(g["name"]) == "cream soda"]

    response = move(client, item["id"], group_id=cream_soda["id"])

    assert response.status_code == 200, response.text
    assert response.json()["group_id"] == cream_soda["id"]
    receipt_items = [i for r in client.get("/receipts").json() for i in r["items"]]
    [moved] = [i for i in receipt_items if i["id"] == item["id"]]
    assert moved["product_group_id"] == cream_soda["id"]


def test_group_picker_lists_matching_groups(client: TestClient) -> None:
    save_expected(client, "IMG_4255")

    response = client.get("/groups", params={"q": "ging"})

    assert response.status_code == 200, response.text
    assert {"ginger", "ginger ale"} <= {norm(g["name"]) for g in response.json()}


def test_a_later_receipt_with_the_same_line_lands_in_the_new_group(client: TestClient) -> None:
    item = save_kims_with_ginger_ale_misgrouped(client)
    assert move(client, item["id"], new_group_name="Ginger Ale").status_code == 200

    later = save_receipt(client, {
        "store_name": "Kim's Mart",
        "purchased_at": "2026-06-20",
        "items": [{"name": "GingerAle, Canada Dry", "source_line": GINGER_ALE_LINE, "price": 1.29}],
    })

    assert norm(later["items"][0]["group_name"]) == "ginger ale"


def test_i_can_only_move_my_own_items(client: TestClient, act_as) -> None:
    item = save_kims_with_ginger_ale_misgrouped(client)

    with act_as(OTHER_USER_ID):
        response = move(client, item["id"], new_group_name="Hijacked")

    assert response.status_code == 404
    receipt_items = [i for r in client.get("/receipts").json() for i in r["items"]]
    [unchanged] = [i for i in receipt_items if i["id"] == item["id"]]
    assert norm(unchanged["group_name"]) == "ginger"


def test_moving_to_an_unknown_group_is_rejected(client: TestClient) -> None:
    item = save_kims_with_ginger_ale_misgrouped(client)

    assert move(client, item["id"], group_id=999_999).status_code == 404
