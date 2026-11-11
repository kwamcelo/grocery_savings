"""#11 Location-aware search. Locked acceptance tests.

Long English cucumber, same variant at: Kim's Mart (IMG_4254, ~0 km from the search
point), City Avenue Market (IMG_4257, ~1.6 km), Save-On-Foods UBC (IMG_4608, ~10.5 km,
and the cheapest at $0.99 paid). No Frills Alma's 3-pack (IMG_5274, ~6.8 km) is a
same-group variant. Store locations come from the expected files as confirmed lookups.

Expected-failure ids live in tests/expected_failures.txt (see CLAUDE.md).
"""

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import inspect, text
from sqlalchemy.orm import Session

from tests.acceptance_support import (
    all_entries,
    assert_ranked,
    at_store,
    compare_prices,
    expected,
    find_product,
    geocode_misses,
    km_between,
    save_expected,
    save_receipt,
    squash,
)
from tests.conftest import OTHER_USER_ID


pytestmark = pytest.mark.ticket(11)

# A point at Kim's Mart, with distinctive digits so a stored copy would be found.
HERE = (49.26271234, -123.09241234)


def cucumber(client: TestClient) -> int:
    for name in ("IMG_4254", "IMG_4257", "IMG_4608", "IMG_5274"):
        save_expected(client, name)
    return find_product(client, "cucumber", group="Cucumber", brand=None)["product_id"]


def nearby(client: TestClient, product_id: int, radius_km: float, **params) -> dict:
    return compare_prices(client, product_id, lat=HERE[0], lng=HERE[1], radius_km=radius_km, **params)


def chains(entries: list[dict]) -> set[str]:
    return {squash(entry["chain"]) for entry in entries}


def test_a_5_km_radius_near_kims_mart_excludes_save_on_ubc(client: TestClient) -> None:
    comparison = nearby(client, cucumber(client), 5)

    assert comparison["location_applied"] is True
    assert comparison["radius_km"] == 5
    assert chains(comparison["exact"]) == {"kimsmart", "cityavenuemarket"}
    assert not at_store(all_entries(comparison), "Save-On-Foods")
    assert not at_store(all_entries(comparison), "No Frills")


def test_a_25_km_radius_includes_save_on_ubc(client: TestClient) -> None:
    comparison = nearby(client, cucumber(client), 25)

    assert chains(comparison["exact"]) == {"kimsmart", "cityavenuemarket", "saveonfoods"}
    assert at_store(comparison["same_group"], "No Frills")


def test_results_stay_sorted_by_price_not_distance(client: TestClient) -> None:
    comparison = nearby(client, cucumber(client), 25)

    exact = comparison["exact"]
    assert_ranked(exact)
    assert squash(exact[0]["chain"]) == "saveonfoods"  # cheapest, and the farthest
    assert exact[0]["distance_km"] == max(entry["distance_km"] for entry in exact)


def test_every_card_has_its_distance(client: TestClient) -> None:
    comparison = nearby(client, cucumber(client), 25)

    for entry in comparison["exact"] + comparison["same_group"]:
        store = next(
            expected(name)["store"]
            for name in ("IMG_4254", "IMG_4257", "IMG_4608", "IMG_5274")
            if squash(expected(name)["store"]["chain"]) == squash(entry["chain"])
        )
        assert entry["distance_km"] is not None
        assert abs(entry["distance_km"] - km_between(*HERE, store["latitude"], store["longitude"])) <= 0.15


def test_a_store_without_coordinates_is_in_the_distance_unknown_group(
    client: TestClient, monkeypatch: pytest.MonkeyPatch
) -> None:
    product_id = cucumber(client)
    geocode_misses(monkeypatch, "Corner Grocer")
    save_receipt(client, {
        "store_name": "Corner Grocer",
        "purchased_at": "2026-10-01",
        "items": [{
            "name": "Long English Cucumber", "quantity": "1", "unit": "ct", "price": 0.50,
            "group": "Cucumber", "attributes": {"variety": "English", "organic": False},
        }],
    })

    comparison = nearby(client, product_id, 5)

    [unknown] = at_store(comparison["distance_unknown"], "Corner Grocer")
    assert unknown["distance_km"] is None
    assert not at_store(comparison["exact"], "Corner Grocer")


def test_the_radius_also_filters_community_prices(client: TestClient, act_as) -> None:
    with act_as(OTHER_USER_ID):
        assert client.patch("/account/sharing", json={"share_prices_publicly": True}).status_code == 200
        for name in ("IMG_4257", "IMG_4608"):
            save_expected(client, name)
    save_expected(client, "IMG_4254")
    product_id = find_product(client, "cucumber", group="Cucumber", brand=None)["product_id"]

    near = nearby(client, product_id, 5)
    far = nearby(client, product_id, 25)

    assert chains(near["community"]) == {"cityavenuemarket"}
    assert chains(far["community"]) == {"cityavenuemarket", "saveonfoods"}
    assert all(entry["distance_km"] is not None for entry in far["community"])


def test_the_search_location_is_never_stored(client: TestClient, db_session: Session) -> None:
    product_id = cucumber(client)

    nearby(client, product_id, 5)

    db_session.expire_all()
    for table in inspect(db_session.get_bind()).get_table_names():
        for row in db_session.execute(text(f'SELECT * FROM "{table}"')).all():
            for value in row:
                assert not (isinstance(value, float) and (abs(value - HERE[0]) < 1e-7 or abs(value - HERE[1]) < 1e-7)), table
                assert not (isinstance(value, str) and ("49.2627123" in value or "123.0924123" in value)), table
