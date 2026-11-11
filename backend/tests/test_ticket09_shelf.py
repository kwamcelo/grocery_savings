"""#9 Shelf-price comparison. Locked acceptance tests.

Ginger history: Kim's Mart $1.99/lb (= $4.39/kg, IMG_4255), No Frills Alma $4.37/kg
(IMG_5274). The shelf price is typed per lb and compared on the results' per-kg basis.

Expected-failure ids live in tests/expected_failures.txt (see CLAUDE.md).
"""

import pytest
from fastapi.testclient import TestClient

from tests.acceptance_support import close, compare_prices, find_product, save_expected


pytestmark = pytest.mark.ticket(9)

LB = 0.453592
TOLERANCE = 0.03


def ginger(client: TestClient) -> int:
    save_expected(client, "IMG_4255")
    save_expected(client, "IMG_5274")
    return find_product(client, "ginger", group="Ginger", organic=False)["product_id"]


def test_a_per_lb_shelf_price_compares_against_per_kg_history(client: TestClient) -> None:
    comparison = compare_prices(client, ginger(client), shelf_price=2.20, shelf_unit="lb", shelf_text="Ginger")

    shelf = comparison["shelf"]
    assert shelf["unit_basis"] == "kg"
    assert close(shelf["normalized_price"], 2.20 / LB, TOLERANCE)
    assert shelf["is_cheapest"] is False
    for entry in comparison["exact"]:
        difference = entry["shelf_difference"]
        assert close(difference["per_basis"], entry["headline_unit_price"] - 2.20 / LB, TOLERANCE)
        assert close(difference["per_shelf_unit"], difference["per_basis"] * LB, TOLERANCE)
        assert difference["cheaper_than_shelf"] is True


def test_the_shelf_price_is_reported_as_the_cheapest_when_nothing_is_cheaper(client: TestClient) -> None:
    comparison = compare_prices(client, ginger(client), shelf_price=1.50, shelf_unit="lb")

    assert comparison["shelf"]["is_cheapest"] is True
    assert comparison["exact"]
    assert not any(entry["shelf_difference"]["cheaper_than_shelf"] for entry in comparison["exact"])
    assert all(entry["shelf_difference"]["per_shelf_unit"] > 0 for entry in comparison["exact"])


def test_without_a_shelf_price_there_is_no_shelf_comparison(client: TestClient) -> None:
    comparison = compare_prices(client, ginger(client))

    assert comparison["shelf"] is None
    assert all(entry["shelf_difference"] is None for entry in comparison["exact"])
