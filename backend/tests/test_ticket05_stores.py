"""#5 Store chain + branch, with name lookup. Locked acceptance tests.

Corpus receipts go through the real flow: upload (Gemini + geocoding replayed), then save
what the preview returned, as the upload page does. A store's location must be visible
through the API (GET /stores) once the receipt is saved.

Expected-failure ids live in tests/expected_failures.txt (see CLAUDE.md).
"""

import pytest
from fastapi.testclient import TestClient

from tests.acceptance_support import (
    BRANCH_RADIUS_KM,
    expected,
    geocode_misses,
    km_between,
    save_receipt,
    squash,
    upload,
    upload_and_save,
)


pytestmark = pytest.mark.ticket(5)

SAVE_ON_UBC = ["IMG_4606", "IMG_4608", "IMG_5468"]
NO_FRILLS_ALMA = ["IMG_4607", "IMG_5274", "IMG_5467"]
KIMS_MART = ["IMG_4254", "IMG_4255"]


def stores_of_chain(client: TestClient, chain: str) -> list[dict]:
    response = client.get("/stores")
    assert response.status_code == 200, response.text
    return [store for store in response.json() if squash(store.get("chain")) == squash(chain)]


def assert_one_branch(client: TestClient, names: list[str]) -> dict:
    receipts = [upload_and_save(client, name)[1] for name in names]
    exp = expected(names[0])["store"]

    stores = stores_of_chain(client, exp["chain"])
    assert len(stores) == 1, f"{exp['chain']}: {len(stores)} stores: {stores}"
    store = stores[0]
    assert {receipt["store_id"] for receipt in receipts} == {store["id"]}
    assert store["latitude"] is not None and store["longitude"] is not None
    off = km_between(exp["latitude"], exp["longitude"], store["latitude"], store["longitude"])
    assert off <= BRANCH_RADIUS_KM, f"{off * 1000:.0f} m from the expected branch"
    return store


def test_save_on_foods_ubc_receipts_resolve_to_one_branch_by_name_lookup(client: TestClient) -> None:
    store = assert_one_branch(client, SAVE_ON_UBC)

    assert store["location_source"] == "name"
    assert "5945 berton" in (store["address"] or "").lower()


def test_no_frills_alma_receipts_resolve_to_one_branch_despite_the_franchise_name(client: TestClient) -> None:
    """IMG_4607/IMG_5274 print "SIMON'S NF VANCOUVER ALMA"; IMG_5467 prints "NOFRILLS"."""
    store = assert_one_branch(client, NO_FRILLS_ALMA)

    assert store["location_source"] == "address"


def test_kims_mart_receipts_resolve_to_one_branch(client: TestClient) -> None:
    assert_one_branch(client, KIMS_MART)


@pytest.mark.parametrize("name", SAVE_ON_UBC)
def test_upload_preview_shows_the_looked_up_address_for_confirmation(client: TestClient, name: str) -> None:
    parsed = upload(client, name)["parsed"]
    exp = expected(name)["store"]

    assert squash(parsed["store_chain"]) == squash("Save-On-Foods")
    lookup = parsed["store_lookup"]
    assert lookup["source"] == "name"
    assert "5945 berton" in (lookup["address"] or "").lower()
    assert km_between(exp["latitude"], exp["longitude"], lookup["latitude"], lookup["longitude"]) <= BRANCH_RADIUS_KM


@pytest.mark.parametrize("name", NO_FRILLS_ALMA)
def test_upload_preview_names_the_chain_not_the_franchisee(client: TestClient, name: str) -> None:
    parsed = upload(client, name)["parsed"]

    assert squash(parsed["store_chain"]) == squash("No Frills")
    assert parsed["store_lookup"]["source"] == "address"


def receipt_at(chain: str, address: str | None, lookup: dict | None, name: str | None = None) -> dict:
    return {
        "store_name": name or chain,
        "store_chain": chain,
        "store_location_text": address,
        "store_lookup": lookup,
        "purchased_at": "2026-10-01",
        "items": [{"name": "Bananas", "price": 1.50, "group": "Bananas"}],
    }


def lookup(lat: float, lng: float, address: str) -> dict:
    return {"address": address, "latitude": lat, "longitude": lng, "source": "address"}


def test_branches_of_one_chain_far_apart_are_separate_stores(client: TestClient) -> None:
    kits = save_receipt(client, receipt_at(
        "Save-On-Foods", "1641 Davie St, Vancouver, BC", lookup(49.2862, -123.1388, "1641 Davie St, Vancouver, BC"),
    ))
    cambie = save_receipt(client, receipt_at(
        "Save-On-Foods", "3535 W 41st Ave, Vancouver, BC", lookup(49.2343, -123.1865, "3535 W 41st Ave, Vancouver, BC"),
    ))

    assert kits["store_id"] != cambie["store_id"]
    assert len(stores_of_chain(client, "Save-On-Foods")) == 2


def test_same_chain_within_100_m_is_one_branch_even_if_written_differently(client: TestClient) -> None:
    first = save_receipt(client, receipt_at(
        "Kim's Mart", "519, 523 E. Broadway, Vancouver, BC V5T 1X4",
        lookup(49.2626876, -123.0924045, "523 E Broadway, Vancouver, BC V5T 1X4"),
    ))
    second = save_receipt(client, receipt_at(
        "Kim's Mart", "523 E Broadway Vancouver",
        lookup(49.2629, -123.0928, "523 E Broadway, Vancouver, BC V5T 1X4"),
        name="KIM'S MART #2",
    ))

    assert first["store_id"] == second["store_id"]


def test_an_independent_store_is_a_chain_of_one(client: TestClient) -> None:
    receipt = save_receipt(client, receipt_at(
        "Aria Market", "837 Bidwell St, Vancouver, BC V6G 2J7",
        lookup(49.2902777, -123.1344236, "837 Bidwell St, Vancouver, BC V6G 2J7"),
    ) | {"store_chain": None})

    store = next(s for s in client.get("/stores").json() if s["id"] == receipt["store_id"])
    assert store["chain"] == "Aria Market"


def test_store_with_no_address_and_failed_lookup_is_saved_with_chain_name_only(
    client: TestClient, monkeypatch: pytest.MonkeyPatch
) -> None:
    geocode_misses(monkeypatch, "Corner Grocer")
    receipt = save_receipt(client, receipt_at("Corner Grocer", None, None))

    store = next(s for s in client.get("/stores").json() if s["id"] == receipt["store_id"])
    assert store["chain"] == "Corner Grocer"
    assert store["latitude"] is None and store["longitude"] is None
    assert store["location_source"] in (None, "none")


def test_upload_preview_falls_back_to_chain_name_when_nothing_is_found(
    client: TestClient, monkeypatch: pytest.MonkeyPatch
) -> None:
    geocode_misses(monkeypatch, "save-on", "saveon", "5945", "ubc")
    parsed = upload(client, "IMG_4606")["parsed"]

    assert squash(parsed["store_chain"]) == squash("Save-On-Foods")
    assert parsed["store_lookup"] is None or parsed["store_lookup"]["source"] == "none"
