"""#3 shared groundwork: schema, migrations, seed, new endpoints exist. Not locked."""

from pathlib import Path

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import create_engine, inspect, text

from app import seed
from app.migrations import run_lightweight_migrations


# Every endpoint the product-first tickets add, and its owner. They return 501 until the
# ticket lands; this test only checks that the route exists.
NEW_ENDPOINTS = [
    ("GET", "/groups?q=ging", 10),
    ("GET", "/search/products?q=ginger", 7),
    ("GET", "/search/products/1/prices", 7),
    ("POST", "/items/1/group", 10),
]


@pytest.mark.parametrize(("method", "path", "ticket"), NEW_ENDPOINTS)
def test_new_endpoints_exist(client: TestClient, method: str, path: str, ticket: int) -> None:
    response = client.request(method, path, json={"new_group_name": "X"} if method == "POST" else None)

    missing = response.status_code in (404, 405) and response.json().get("detail") in (
        "Not Found",
        "Method Not Allowed",
    )
    assert not missing, f"#{ticket} route {method} {path} is missing"


def test_seed_runs_cleanly_on_a_fresh_database(tmp_path: Path) -> None:
    # In-process with its own engine: `python -m app.seed` would use backend/.env's
    # DATABASE_URL (loaded with override) and wipe the developer's database.
    engine = create_engine(f"sqlite:///{tmp_path / 'seed.db'}")

    seed.run(engine, reset=True)
    seed.run(engine, reset=True, user_ids=["me"])  # reset again, plus a user's own copy
    seed.run(engine, reset=False, user_ids=["me"])  # re-running without reset is idempotent

    with engine.connect() as connection:
        receipts = connection.execute(text("SELECT COUNT(*) FROM receipts")).scalar_one()
    assert receipts == 2 * len(seed.RECEIPTS)
    with engine.connect() as connection:
        groups = connection.execute(text("SELECT COUNT(*) FROM product_groups")).scalar_one()
        organic = connection.execute(
            text("SELECT COUNT(*) FROM normalized_products WHERE attributes LIKE '%organic%'")
        ).scalar_one()
        deals = connection.execute(text("SELECT COUNT(*) FROM receipt_items WHERE deal IS NOT NULL")).scalar_one()
        chains = connection.execute(text("SELECT COUNT(*) FROM stores WHERE chain IS NOT NULL AND latitude IS NOT NULL")).scalar_one()
    assert groups > 0 and organic > 0 and deals > 0 and chains > 0


def test_migrations_add_the_new_columns_to_an_old_database(tmp_path: Path) -> None:
    engine = create_engine(f"sqlite:///{tmp_path / 'old.db'}")
    with engine.begin() as connection:
        connection.execute(text("CREATE TABLE users (id VARCHAR(120) PRIMARY KEY)"))
        connection.execute(text("CREATE TABLE stores (id INTEGER PRIMARY KEY, name VARCHAR(255))"))
        connection.execute(text("CREATE UNIQUE INDEX ix_stores_name ON stores (name)"))
        connection.execute(text("CREATE TABLE normalized_products (id INTEGER PRIMARY KEY, name VARCHAR(255), category VARCHAR(120))"))
        connection.execute(text("CREATE UNIQUE INDEX ix_normalized_products_name ON normalized_products (name)"))
        connection.execute(text("CREATE TABLE product_aliases (id INTEGER PRIMARY KEY, normalized_product_id INTEGER, alias VARCHAR(255))"))
        connection.execute(text("CREATE TABLE receipts (id INTEGER PRIMARY KEY, store_id INTEGER)"))
        connection.execute(text("CREATE TABLE receipt_items (id INTEGER PRIMARY KEY, receipt_id INTEGER, price FLOAT)"))

    run_lightweight_migrations(engine)

    inspector = inspect(engine)
    columns = {table: {c["name"] for c in inspector.get_columns(table)} for table in inspector.get_table_names()}
    assert {"chain", "branch", "address", "location_source"} <= columns["stores"]
    assert {"user_id", "group_id", "brand", "attributes"} <= columns["normalized_products"]
    assert "user_id" in columns["product_aliases"]
    assert "upload_id" in columns["receipts"]
    assert {"source_line", "regular_price", "deal"} <= columns["receipt_items"]
    for table in ("stores", "normalized_products"):
        assert not [i for i in inspector.get_indexes(table) if i["unique"] and i["column_names"] == ["name"]]


def test_saving_with_group_brand_and_attributes_creates_one_variant_per_identity(client: TestClient) -> None:
    def receipt(organic: bool, price: float) -> dict:
        return {
            "store_name": "Kim's Mart",
            "purchased_at": "2026-06-01",
            "items": [{
                "name": "Ginger", "price": price, "quantity": "0.2", "unit": "lb",
                "group": "Ginger", "attributes": {"organic": organic},
                "source_line": f"{'ORG ' if organic else ''}GINGER {price}",
            }],
        }

    first = client.post("/receipts", json=receipt(False, 0.44)).json()["items"][0]
    again = client.post("/receipts", json=receipt(False, 0.50)).json()["items"][0]
    organic = client.post("/receipts", json=receipt(True, 0.90)).json()["items"][0]

    assert first["normalized_product_id"] == again["normalized_product_id"]
    assert organic["normalized_product_id"] != first["normalized_product_id"]
    assert organic["product_group_id"] == first["product_group_id"]
    assert organic["group_name"] == "Ginger" and organic["attributes"] == {"organic": True}
    assert first["regular_price"] == 0.44 and first["deal"] is None
