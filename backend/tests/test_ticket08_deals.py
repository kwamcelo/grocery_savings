"""#8 Deal display + paid/regular toggle. Locked acceptance tests.

The paid-price default itself is covered by #7
(test_multi_buy_ranks_at_paid_price_per_unit_by_default).

Long English cucumber, same variant at three stores:
- Kim's Mart (IMG_4254): 2 @ $1.99, 2 for $2.99 -> $1.495 paid / $1.99 regular
- City Avenue (IMG_4257): 1 @ $1.49, no deal    -> $1.49 paid / $1.49 regular
- Save-On UBC (IMG_4608): 2 @ $2.99, card $0.99 -> $0.99 paid / $2.99 regular

Expected-failure ids live in tests/expected_failures.txt (see CLAUDE.md).
"""

import pytest
from fastapi.testclient import TestClient

from tests.acceptance_support import (
    assert_ranked,
    close,
    compare_prices,
    find_product,
    save_expected,
    squash,
    the_entry_at,
)


pytestmark = pytest.mark.ticket(8)


def cucumber(client: TestClient) -> int:
    for name in ("IMG_4254", "IMG_4257", "IMG_4608"):
        save_expected(client, name)
    return find_product(client, "cucumber", group="Cucumber", brand=None)["product_id"]


def chains(entries: list[dict]) -> list[str]:
    return [squash(entry["chain"]) for entry in entries]


def test_multi_buy_ranks_at_the_regular_price_when_asked(client: TestClient) -> None:
    """KOBE Melon Cream Soda: 2 @ $1.99, 2 for $2.99 -> $1.99 each at the regular price."""
    save_expected(client, "IMG_4254")
    soda = find_product(client, "cream soda", group="Cream Soda")

    comparison = compare_prices(client, soda["product_id"], price_basis="regular")

    assert comparison["price_basis"] == "regular"
    kims = the_entry_at(comparison["exact"], "Kim's Mart")
    assert close(kims["headline_unit_price"], 1.99)
    assert close(kims["regular_unit_price"], 1.99)
    assert close(kims["paid_unit_price"], 1.495)


def test_the_toggle_reranks_stores(client: TestClient) -> None:
    product_id = cucumber(client)

    paid = compare_prices(client, product_id)
    regular = compare_prices(client, product_id, price_basis="regular")

    assert chains(paid["exact"]) == ["saveonfoods", "cityavenuemarket", "kimsmart"]
    assert chains(regular["exact"]) == ["cityavenuemarket", "kimsmart", "saveonfoods"]
    assert_ranked(paid["exact"])
    assert_ranked(regular["exact"])


def test_results_with_a_deal_carry_the_deal_text_and_regular_price(client: TestClient) -> None:
    comparison = compare_prices(client, cucumber(client))

    save_on = the_entry_at(comparison["exact"], "Save-On-Foods")
    assert save_on["most_recent"]["deal"] == "Card price $0.99 each"
    assert close(save_on["most_recent"]["price"], 1.98)
    assert close(save_on["most_recent"]["regular_price"], 5.98)
    assert close(save_on["paid_unit_price"], 0.99)
    assert close(save_on["regular_unit_price"], 2.99)


def test_results_without_a_deal_have_no_deal(client: TestClient) -> None:
    comparison = compare_prices(client, cucumber(client))

    city = the_entry_at(comparison["exact"], "City Avenue")
    assert city["most_recent"]["deal"] is None
    assert close(city["most_recent"]["regular_price"], city["most_recent"]["price"])
    assert close(city["paid_unit_price"], city["regular_unit_price"])
