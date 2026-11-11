import json
from datetime import date
from pathlib import Path

import pytest
from fastapi.testclient import TestClient
from sqlalchemy.orm import Session

from app.services.geocoding import GeocodeResult
from app.services.parser import ParsedItem, ParsedReceipt
from app.models import NormalizedProduct, ProductAlias, Receipt, ReceiptItem, Store, User


def create_product_fixture(db: Session) -> NormalizedProduct:
    product = NormalizedProduct(name="Mexican Mango", category="Produce")
    db.add(product)
    db.flush()
    db.add_all(
        [
            ProductAlias(normalized_product_id=product.id, alias="mango mx"),
            ProductAlias(normalized_product_id=product.id, alias="mex mango"),
            ProductAlias(normalized_product_id=product.id, alias="mangos"),
        ]
    )
    db.commit()
    return product


def create_purchase(
    db: Session,
    product: NormalizedProduct,
    store_name: str,
    raw_name: str,
    price: float,
    quantity: float | None,
    unit: str | None,
    purchased_at: date,
    unit_price: float | None = None,
    unit_price_unit: str | None = None,
) -> None:
    user = db.get(User, "test-user")
    if not user:
        user = User(id="test-user", email="test@example.com")
        db.add(user)
        db.flush()

    store = Store(name=store_name, user_id=user.id)
    db.add(store)
    db.flush()
    receipt = Receipt(
        user_id=user.id,
        store_id=store.id,
        purchased_at=purchased_at,
        raw_text=f"{store_name}\n{raw_name} {price}",
    )
    db.add(receipt)
    db.flush()
    db.add(
        ReceiptItem(
            user_id=user.id,
            receipt_id=receipt.id,
            store_id=store.id,
            normalized_product_id=product.id,
            raw_item_name=raw_name,
            price=price,
            quantity=quantity,
            unit=unit,
            unit_price=unit_price,
            unit_price_unit=unit_price_unit,
            purchased_at=purchased_at,
            is_public=False,
        )
    )
    db.commit()


def fake_geocoding(monkeypatch: pytest.MonkeyPatch, found: dict[str, GeocodeResult]) -> list[str]:
    """Geocoding for made-up stores: `found` answers, anything else finds nothing."""
    seen: list[str] = []

    def geocode(query: str) -> GeocodeResult | None:
        seen.append(query)
        return found.get(query)

    monkeypatch.setattr("app.services.geocoding.geocode_address", geocode)
    return seen


def test_save_receipt_persists_corrected_items(client: TestClient, monkeypatch: pytest.MonkeyPatch) -> None:
    fake_geocoding(monkeypatch, {})
    response = client.post(
        "/receipts",
        json={
            "store_name": "Demo Market",
            "store_location_text": "100 Test St Vancouver BC",
            "purchased_at": "2026-06-08",
            "raw_text": "Demo Market\nMilk 2L 4.99",
            "items": [
                {
                    "name": "Milk",
                    "quantity": "2",
                    "unit": "l",
                    "price": 4.99,
                    "source_line": "Milk 2L 4.99",
                    "normalized_product_id": None,
                    "reject_normalization_suggestion": False,
                }
            ],
        },
    )

    assert response.status_code == 200
    body = response.json()
    assert body["store_name"] == "Demo Market"
    assert body["items"][0]["raw_item_name"] == "Milk"
    assert body["items"][0]["quantity"] == 2.0
    assert body["items"][0]["unit"] == "l"
    assert body["items"][0]["unit_price"] is None
    assert body["items"][0]["unit_price_unit"] is None


def test_saved_store_without_a_confirmed_lookup_is_geocoded_in_the_background(
    client: TestClient, monkeypatch: pytest.MonkeyPatch
) -> None:
    seen = fake_geocoding(monkeypatch, {
        "Demo Market, 100 Test St Vancouver BC": GeocodeResult(
            latitude=49.25, longitude=-123.1, address="100 Test St, Vancouver, BC"
        ),
    })
    response = client.post(
        "/receipts",
        json={
            "store_name": "Demo Market",
            "store_location_text": "100 Test St Vancouver BC",
            "items": [{"name": "Milk", "price": 4.99}],
        },
    )
    assert response.status_code == 200, response.text

    store = next(s for s in client.get("/stores").json() if s["id"] == response.json()["store_id"])
    assert seen == ["Demo Market, 100 Test St Vancouver BC"]
    assert (store["latitude"], store["longitude"]) == (49.25, -123.1)
    assert store["address"] == "100 Test St, Vancouver, BC"
    assert store["location_source"] == "address"


def test_account_sharing_updates_existing_receipts_and_items(
    client: TestClient,
    db_session: Session,
) -> None:
    product = NormalizedProduct(name="Oats", category="Pantry")
    db_session.add(product)
    db_session.flush()
    create_purchase(
        db_session,
        product,
        "Store A",
        "Oats",
        4.99,
        1,
        "kg",
        date(2026, 6, 1),
    )

    response = client.patch("/account/sharing", json={"share_prices_publicly": True})

    assert response.status_code == 200
    assert response.json()["share_prices_publicly"] is True
    receipt = db_session.query(Receipt).filter_by(user_id="test-user").one()
    item = db_session.query(ReceiptItem).filter_by(user_id="test-user").one()
    assert receipt.share_prices_publicly is True
    assert item.is_public is True


def test_delete_account_removes_user_owned_data(
    client: TestClient,
    db_session: Session,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.setattr("app.main.delete_supabase_user", lambda user_id: False)
    product = NormalizedProduct(name="Rice", category="Pantry")
    db_session.add(product)
    db_session.flush()
    create_purchase(
        db_session,
        product,
        "Store A",
        "Rice",
        9.99,
        5,
        "kg",
        date(2026, 6, 1),
    )

    response = client.delete("/account")

    assert response.status_code == 200
    assert response.json() == {"deleted": True, "auth_account_deleted": False}
    assert db_session.query(User).filter_by(id="test-user").count() == 0
    assert db_session.query(Receipt).filter_by(user_id="test-user").count() == 0
    assert db_session.query(ReceiptItem).filter_by(user_id="test-user").count() == 0
    assert db_session.query(Store).filter_by(user_id="test-user").count() == 0


def test_product_search_matches_aliases_and_raw_names(
    client: TestClient,
    db_session: Session,
) -> None:
    product = create_product_fixture(db_session)
    create_purchase(
        db_session,
        product,
        "Fresh Market",
        "MANGO MX",
        2.99,
        1,
        "ct",
        date(2026, 6, 1),
    )

    response = client.get("/products/search", params={"q": "Mexican mangos"})

    assert response.status_code == 200
    body = response.json()
    assert body[0]["name"] == "Mexican Mango"
    assert "MANGO MX" in body[0]["matched_raw_item_names"]


def test_compare_prices_prefers_receipt_unit_price_when_available(
    client: TestClient,
    db_session: Session,
) -> None:
    product = NormalizedProduct(name="Milk", category="Dairy")
    db_session.add(product)
    db_session.flush()
    db_session.add(ProductAlias(normalized_product_id=product.id, alias="milk"))
    db_session.commit()

    create_purchase(
        db_session,
        product,
        "Store A",
        "Milk 2L",
        5.00,
        2,
        "l",
        date(2026, 6, 1),
        unit_price=2.25,
        unit_price_unit="l",
    )
    create_purchase(db_session, product, "Store B", "Milk 1L", 3.00, 1, "l", date(2026, 6, 2))

    response = client.get("/items/compare", params={"name": "milk"})

    assert response.status_code == 200
    body = response.json()
    assert body["by_store"][0]["store_name"] == "Store A"
    assert body["by_store"][0]["lowest_unit_price"] == 2.25
    assert body["by_store"][0]["comparison_reliable"] is True
    assert body["matches"][0]["source_unit_price"] == 2.25
    assert body["matches"][0]["source_unit_price_unit"] == "l"


def test_compare_prices_flags_missing_units(
    client: TestClient,
    db_session: Session,
) -> None:
    product = NormalizedProduct(name="Spinach", category="Produce")
    db_session.add(product)
    db_session.flush()
    db_session.add(ProductAlias(normalized_product_id=product.id, alias="spinach"))
    db_session.commit()

    create_purchase(db_session, product, "Store A", "Spinach", 3.29, None, None, date(2026, 6, 1))

    response = client.get("/items/compare", params={"name": "spinach"})

    assert response.status_code == 200
    body = response.json()
    assert body["by_store"][0]["comparison_reliable"] is False
    assert "Missing quantity or unit" in body["by_store"][0]["comparison_warning"]


def test_compare_prices_excludes_other_users_public_items_for_private_phase(
    client: TestClient,
    db_session: Session,
) -> None:
    product = NormalizedProduct(name="Bananas", category="Produce")
    db_session.add(product)
    db_session.flush()
    db_session.add(ProductAlias(normalized_product_id=product.id, alias="bananas"))
    user = User(id="other-user", email="other@example.com")
    db_session.add(user)
    db_session.flush()
    other_store = Store(
        name="Other Store",
        user_id=user.id,
        latitude=49.262,
        longitude=-123.101,
    )
    db_session.add(other_store)
    db_session.flush()
    other_receipt = Receipt(
        user_id=user.id,
        store_id=other_store.id,
        purchased_at=date(2026, 6, 3),
        raw_text="Other Store\nBananas 0.99",
        share_prices_publicly=True,
    )
    db_session.add(other_receipt)
    db_session.flush()
    db_session.add(
        ReceiptItem(
            user_id=user.id,
            receipt_id=other_receipt.id,
            store_id=other_store.id,
            normalized_product_id=product.id,
            raw_item_name="Bananas",
            price=0.99,
            quantity=1,
            unit="kg",
            purchased_at=date(2026, 6, 3),
            is_public=True,
        )
    )
    db_session.commit()

    create_purchase(
        db_session,
        product,
        "My Store",
        "Bananas",
        2.99,
        1,
        "kg",
        date(2026, 6, 4),
    )

    response = client.get(
        "/items/compare",
        params={
            "name": "bananas",
            "lat": 49.263,
            "lng": -123.102,
            "radius_km": 5,
        },
    )

    assert response.status_code == 200
    body = response.json()
    assert [store["store_name"] for store in body["by_store"]] == ["My Store"]
    assert [match["store_name"] for match in body["matches"]] == ["My Store"]
    assert body["community_prices"][0]["store_name"] == "Other Store"
    assert body["community_prices"][0]["product_name"] == "Bananas"
    assert body["community_prices"][0]["price"] == 0.99
    assert body["community_prices"][0]["distance_km"] < 1
    assert body["community_prices"][0]["maps_url"].startswith("https://www.google.com/maps")
    assert "receipt_id" not in body["community_prices"][0]
    assert "user_id" not in body["community_prices"][0]


def test_community_prices_exclude_other_users_private_items(
    client: TestClient,
    db_session: Session,
) -> None:
    product = NormalizedProduct(name="Tomatoes", category="Produce")
    db_session.add(product)
    db_session.flush()
    db_session.add(ProductAlias(normalized_product_id=product.id, alias="tomatoes"))
    user = User(id="other-user", email="other@example.com")
    db_session.add(user)
    db_session.flush()
    other_store = Store(name="Private Store", user_id=user.id)
    db_session.add(other_store)
    db_session.flush()
    other_receipt = Receipt(
        user_id=user.id,
        store_id=other_store.id,
        purchased_at=date(2026, 6, 3),
        raw_text="Private Store\nTomatoes 3.99",
        share_prices_publicly=False,
    )
    db_session.add(other_receipt)
    db_session.flush()
    db_session.add(
        ReceiptItem(
            user_id=user.id,
            receipt_id=other_receipt.id,
            store_id=other_store.id,
            normalized_product_id=product.id,
            raw_item_name="Tomatoes",
            price=3.99,
            quantity=1,
            unit="kg",
            purchased_at=date(2026, 6, 3),
            is_public=False,
        )
    )
    db_session.commit()

    response = client.get(
        "/items/compare",
        params={
            "name": "tomatoes",
            "lat": 49.263,
            "lng": -123.102,
            "radius_km": 5,
        },
    )

    assert response.status_code == 200
    body = response.json()
    assert body["matches"] == []
    assert body["by_store"] == []
    assert body["community_prices"] == []


def test_community_prices_require_search_location(
    client: TestClient,
    db_session: Session,
) -> None:
    product = NormalizedProduct(name="Apples", category="Produce")
    db_session.add(product)
    db_session.flush()
    db_session.add(ProductAlias(normalized_product_id=product.id, alias="apples"))
    user = User(id="other-user", email="other@example.com")
    db_session.add(user)
    db_session.flush()
    other_store = Store(
        name="Mapped Store",
        user_id=user.id,
        latitude=49.262,
        longitude=-123.101,
    )
    db_session.add(other_store)
    db_session.flush()
    other_receipt = Receipt(
        user_id=user.id,
        store_id=other_store.id,
        purchased_at=date(2026, 6, 3),
        raw_text="Mapped Store\nApples 3.99",
        share_prices_publicly=True,
    )
    db_session.add(other_receipt)
    db_session.flush()
    db_session.add(
        ReceiptItem(
            user_id=user.id,
            receipt_id=other_receipt.id,
            store_id=other_store.id,
            normalized_product_id=product.id,
            raw_item_name="Apples",
            price=3.99,
            quantity=1,
            unit="kg",
            purchased_at=date(2026, 6, 3),
            is_public=True,
        )
    )
    db_session.commit()

    response = client.get("/items/compare", params={"name": "apples"})

    assert response.status_code == 200
    assert response.json()["community_prices"] == []


def test_receipt_image_fixtures_are_uploadable_when_present(
    client: TestClient,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    receipt_dir = Path(__file__).resolve().parents[1] / "test_receipts"
    image_paths = [
        path
        for path in receipt_dir.glob("*")
        if path.suffix.lower() in {".jpg", ".jpeg", ".png", ".webp", ".tif", ".tiff"}
    ]
    if not image_paths:
        pytest.skip("No image receipts found in backend/test_receipts.")

    def fake_extract_receipt_from_image(image_bytes: bytes, mime_type: str | None = None):
        parsed = ParsedReceipt(
            store_name="Demo Market",
            store_location_text="100 Test St Vancouver BC",
            purchased_at=None,
            items=[
                ParsedItem(
                    line="Milk 2L 4.99",
                    name="Milk",
                    quantity="2",
                    unit="l",
                    unit_price=None,
                    unit_price_unit=None,
                    price=4.99,
                )
            ],
        )
        return "Demo Market\nMilk 2L 4.99", parsed

    monkeypatch.setattr("app.main.extract_receipt_from_image", fake_extract_receipt_from_image)
    fake_geocoding(monkeypatch, {})

    image_path = image_paths[0]
    response = client.post(
        "/receipts/upload",
        files={"file": (image_path.name, image_path.read_bytes(), "image/png")},
    )

    assert response.status_code == 200
    assert response.json()["extracted_text"]


def test_receipt_pdf_upload_is_allowed(
    client: TestClient,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    def fake_extract_receipt_from_image(file_bytes: bytes, mime_type: str | None = None):
        assert mime_type == "application/pdf"
        parsed = ParsedReceipt(
            store_name="PDF Market",
            store_location_text=None,
            purchased_at=None,
            items=[
                ParsedItem(
                    line="Apples 3.99",
                    name="Apples",
                    quantity=None,
                    unit=None,
                    unit_price=None,
                    unit_price_unit=None,
                    price=3.99,
                )
            ],
        )
        return "PDF Market\nApples 3.99", parsed

    monkeypatch.setattr("app.main.extract_receipt_from_image", fake_extract_receipt_from_image)

    response = client.post(
        "/receipts/upload",
        files={"file": ("receipt.pdf", b"%PDF-1.4\n%test", "application/pdf")},
    )

    assert response.status_code == 200
    assert response.json()["original_filename"] == "receipt.pdf"


def test_img_4255_expected_payload_saves_explicit_unit_prices(client: TestClient) -> None:
    expected_path = Path(__file__).resolve().parents[1] / "test_receipts" / "IMG_4255_expected.json"
    payload = json.loads(expected_path.read_text())

    response = client.post("/receipts", json=payload)

    assert response.status_code == 200
    body = response.json()
    sweet_potato = next(item for item in body["items"] if item["raw_item_name"] == "Sweet Potato")
    assert sweet_potato["quantity"] == 1.81
    assert sweet_potato["unit"] == "lb"
    assert sweet_potato["unit_price"] == 1.99
    assert sweet_potato["unit_price_unit"] == "lb"
