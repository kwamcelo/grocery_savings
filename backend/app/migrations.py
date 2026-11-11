from sqlalchemy import inspect, text
from sqlalchemy.engine import Engine


# New tables (product_groups, receipt_uploads) are created by `Base.metadata.create_all`;
# only columns added to existing tables need an entry here.
SQLITE_COLUMN_MIGRATIONS = {
    "users": {
        "share_prices_publicly": "ALTER TABLE users ADD COLUMN share_prices_publicly BOOLEAN DEFAULT 0 NOT NULL",
    },
    "stores": {
        "location_text": "ALTER TABLE stores ADD COLUMN location_text VARCHAR(500)",
        "user_id": "ALTER TABLE stores ADD COLUMN user_id VARCHAR(120)",
        "latitude": "ALTER TABLE stores ADD COLUMN latitude FLOAT",
        "longitude": "ALTER TABLE stores ADD COLUMN longitude FLOAT",
        "geocoded_at": "ALTER TABLE stores ADD COLUMN geocoded_at DATETIME",
        "maps_place_id": "ALTER TABLE stores ADD COLUMN maps_place_id VARCHAR(255)",
        "chain": "ALTER TABLE stores ADD COLUMN chain VARCHAR(255)",
        "branch": "ALTER TABLE stores ADD COLUMN branch VARCHAR(255)",
        "address": "ALTER TABLE stores ADD COLUMN address VARCHAR(500)",
        "location_source": "ALTER TABLE stores ADD COLUMN location_source VARCHAR(20)",
    },
    "normalized_products": {
        "user_id": "ALTER TABLE normalized_products ADD COLUMN user_id VARCHAR(120)",
        "group_id": "ALTER TABLE normalized_products ADD COLUMN group_id INTEGER",
        "brand": "ALTER TABLE normalized_products ADD COLUMN brand VARCHAR(255)",
        "attributes": "ALTER TABLE normalized_products ADD COLUMN attributes JSON",
    },
    "product_aliases": {
        "user_id": "ALTER TABLE product_aliases ADD COLUMN user_id VARCHAR(120)",
    },
    "receipts": {
        "image_path": "ALTER TABLE receipts ADD COLUMN image_path VARCHAR(500)",
        "user_id": "ALTER TABLE receipts ADD COLUMN user_id VARCHAR(120)",
        "share_prices_publicly": "ALTER TABLE receipts ADD COLUMN share_prices_publicly BOOLEAN DEFAULT 0 NOT NULL",
        "upload_id": "ALTER TABLE receipts ADD COLUMN upload_id VARCHAR(64)",
    },
    "receipt_items": {
        "unit_price": "ALTER TABLE receipt_items ADD COLUMN unit_price FLOAT",
        "unit_price_unit": "ALTER TABLE receipt_items ADD COLUMN unit_price_unit VARCHAR(40)",
        "user_id": "ALTER TABLE receipt_items ADD COLUMN user_id VARCHAR(120)",
        "is_public": "ALTER TABLE receipt_items ADD COLUMN is_public BOOLEAN DEFAULT 0 NOT NULL",
        "source_line": "ALTER TABLE receipt_items ADD COLUMN source_line VARCHAR(500)",
        "regular_price": "ALTER TABLE receipt_items ADD COLUMN regular_price FLOAT",
        "deal": "ALTER TABLE receipt_items ADD COLUMN deal VARCHAR(255)",
    },
}

# Unique single-column indexes from older schemas that are no longer unique:
# store names (stores are per user) and product names (products are per-user variants).
FORMERLY_UNIQUE_INDEXES = {
    "stores": ("name", "ix_stores_name"),
    "normalized_products": ("name", "ix_normalized_products_name"),
}


def run_lightweight_migrations(engine: Engine) -> None:
    """Additive SQLite migrations for local development.

    This project does not use Alembic. These migrations keep existing local databases
    usable when new nullable columns are added. They do not backfill data, and they can't
    rebuild table-level constraints: a database created before per-user aliases still has a
    global unique constraint on product_aliases.alias, so wipe it with
    `python -m app.seed --reset` (the product-first schema expects a fresh database).
    """
    if engine.dialect.name != "sqlite":
        return

    inspector = inspect(engine)
    existing_tables = set(inspector.get_table_names())

    with engine.begin() as connection:
        for table_name, migrations in SQLITE_COLUMN_MIGRATIONS.items():
            if table_name not in existing_tables:
                continue

            existing_columns = {
                column["name"] for column in inspector.get_columns(table_name)
            }
            for column_name, statement in migrations.items():
                if column_name not in existing_columns:
                    connection.execute(text(statement))

        for table_name, (column_name, index_name) in FORMERLY_UNIQUE_INDEXES.items():
            if table_name not in existing_tables:
                continue
            for index in inspector.get_indexes(table_name):
                if index.get("unique") and index.get("column_names") == [column_name]:
                    quoted = str(index["name"]).replace('"', '""')
                    connection.execute(text(f'DROP INDEX "{quoted}"'))
            connection.execute(
                text(f"CREATE INDEX IF NOT EXISTS {index_name} ON {table_name} ({column_name})")
            )
