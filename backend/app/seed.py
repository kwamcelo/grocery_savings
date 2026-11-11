"""Demo data for local development, in the product-first shape.

    python -m app.seed --reset                 # wipe and reseed the local database
    python -m app.seed --reset --user-id <id>  # also give your Supabase user its own copy

Seeds a "seed-user" who shares prices publicly, so any signed-in user sees the demo
receipts as community prices. Stores are chain + branch with coordinates; products are
variants (group, brand, attributes) with per-user aliases; deal lines carry the regular
price and deal text. Prices are taken from the receipt corpus in test_receipts/.
"""

import argparse
import re
from datetime import date

from sqlalchemy import select
from sqlalchemy.engine import Engine
from sqlalchemy.orm import Session, sessionmaker

from .db import Base
from .migrations import run_lightweight_migrations
from .models import NormalizedProduct, ProductAlias, ProductGroup, Receipt, ReceiptItem, Store, User


SEED_USER_ID = "seed-user"

STORES = {
    "kims": {
        "name": "Kim's Mart",
        "chain": "Kim's Mart",
        "branch": None,
        "location_text": "519, 523 E. Broadway, Vancouver, BC V5T 1X4",
        "address": "519, 523 E. Broadway, Vancouver, BC V5T 1X4",
        "location_source": "address",
        "latitude": 49.2626876,
        "longitude": -123.0924045,
    },
    "no_frills_alma": {
        "name": "No Frills Vancouver Alma",
        "chain": "No Frills",
        "branch": "Vancouver Alma",
        "location_text": "130-2083 Alma St, Vancouver, BC V6R 4N6",
        "address": "130-2083 Alma St, Vancouver, BC V6R 4N6",
        "location_source": "address",
        "latitude": 49.2681802,
        "longitude": -123.1859977,
    },
    "save_on_ubc": {
        "name": "Save-On-Foods UBC",
        "chain": "Save-On-Foods",
        "branch": "UBC",
        "location_text": None,
        "address": "5945 Berton Ave, Vancouver, BC V6S 0B3",
        "location_source": "name",
        "latitude": 49.2548663,
        "longitude": -123.2373477,
    },
    "city_avenue": {
        "name": "City Avenue Market - Commercial Dr",
        "chain": "City Avenue Market",
        "branch": "Commercial Dr",
        "location_text": "2279 Commercial Drive, Vancouver, BC V5N 4B6",
        "address": "2279 Commercial Drive, Vancouver, BC V5N 4B6",
        "location_source": "address",
        "latitude": 49.264236,
        "longitude": -123.0699719,
    },
}

# (source line, product name, group, brand, attributes, quantity, unit, unit price,
#  unit price unit, paid, regular, deal)
RECEIPTS = [
    {
        "store": "kims",
        "purchased_at": date(2026, 5, 19),
        "items": [
            ("GingerAle, Canada Dry 355ml 1.29", "Ginger Ale", "Ginger Ale", "Canada Dry",
             {"size": 355, "size_unit": "ml"}, 355, "ml", None, None, 1.29, 1.29, None),
            ("Ginger 0.22 lb @ $1.99/lb", "Ginger", "Ginger", None, {}, 0.22, "lb", 1.99, "lb", 0.44, 0.44, None),
            ("Avocado 2 @ $1.99 Multiple Item 2 @ $2.99", "Avocado", "Avocado", None, {}, 2, "ct", 1.99, "ct",
             2.99, 3.98, "2 for $2.99"),
        ],
    },
    {
        "store": "kims",
        "purchased_at": date(2026, 6, 3),
        "items": [
            ("Long English Cucumber 2 @ $1.99 Multiple Item 2 @ $2.99", "Long English Cucumber", "Cucumber",
             None, {"variety": "English"}, 2, "ct", 1.99, "ct", 2.99, 3.98, "2 for $2.99"),
            ("Avocado 3 @ $1.99 Multiple Item 3 @ $4.98", "Avocado", "Avocado", None, {}, 3, "ct", 1.99, "ct",
             4.98, 5.97, "3 for $4.98"),
        ],
    },
    {
        "store": "no_frills_alma",
        "purchased_at": date(2026, 9, 14),
        "items": [
            ("GINGER ROOT 0.080 kg @ $4.37/kg", "Ginger Root", "Ginger", None, {}, 0.08, "kg", 4.37, "kg",
             0.35, 0.35, None),
            ("TOV GH RED 1.450 kg @ $5.47/kg", "Tomatoes on the Vine", "Tomatoes", None,
             {"variety": "on the vine", "greenhouse": True, "color": "red"}, 1.45, "kg", 5.47, "kg",
             7.93, 7.93, None),
            ("LEAN GROUND BEEF 24.49", "Lean Ground Beef", "Ground Beef", None, {"fat": "lean"},
             None, None, None, None, 24.49, 24.49, None),
        ],
    },
    {
        "store": "save_on_ubc",
        "purchased_at": date(2026, 10, 27),
        "items": [
            ("Tomatoes/Vine Org 1.135 kg @ $13.21/kg", "Organic Tomatoes on the Vine", "Tomatoes", None,
             {"organic": True, "variety": "on the vine"}, 1.135, "kg", 13.21, "kg", 14.99, 14.99, None),
            ("AVOCADOS 2 @ 2.99 5.98 Card 3/$5.00 Save -2.65", "Avocados", "Avocado", None, {}, 2, "ct",
             2.99, "ct", 3.33, 5.98, "Card 3 for $5.00"),
            ("Organic Ginger 0.100 kg @ $9.90/kg", "Organic Ginger", "Ginger", None, {"organic": True},
             0.1, "kg", 9.90, "kg", 0.99, 0.99, None),
        ],
    },
    {
        "store": "city_avenue",
        "purchased_at": date(2026, 5, 27),
        "items": [
            ("Long English Cucumbers Each 1 @ $1.49 each (4/$5.00)", "Long English Cucumbers", "Cucumber",
             None, {"variety": "English"}, 1, "ct", 1.49, "ct", 1.49, 1.49, None),
        ],
    },
]


def canonical(value: str) -> str:
    return re.sub(r"[^a-z0-9]+", " ", value.lower()).strip()


def reset_database(engine: Engine) -> None:
    Base.metadata.drop_all(bind=engine)
    Base.metadata.create_all(bind=engine)


def create_tables(engine: Engine) -> None:
    Base.metadata.create_all(bind=engine)
    run_lightweight_migrations(engine)


def seed_user(db: Session, user_id: str, share: bool | None) -> User:
    """`share=None` keeps an existing user's sharing preference (new users don't share)."""
    user = db.get(User, user_id)
    if not user:
        user = User(id=user_id, display_name="Demo shopper" if user_id == SEED_USER_ID else None)
        db.add(user)
    if share is not None:
        user.share_prices_publicly = share
    elif user.share_prices_publicly is None:
        user.share_prices_publicly = False
    db.flush()
    return user


def group_named(db: Session, name: str) -> ProductGroup:
    group = db.scalar(select(ProductGroup).where(ProductGroup.normalized_name == canonical(name)))
    if not group:
        group = ProductGroup(name=name, normalized_name=canonical(name))
        db.add(group)
        db.flush()
    return group


def variant(db: Session, user: User, name: str, group: str, brand: str | None, attributes: dict) -> NormalizedProduct:
    group_row = group_named(db, group)
    for product in db.scalars(
        select(NormalizedProduct).where(
            NormalizedProduct.user_id == user.id, NormalizedProduct.group_id == group_row.id
        )
    ):
        if product.brand == brand and (product.attributes or {}) == attributes:
            return product
    product = NormalizedProduct(
        user_id=user.id, group_id=group_row.id, name=name, brand=brand, attributes=attributes or None
    )
    db.add(product)
    db.flush()
    return product


def seed_for_user(db: Session, user: User) -> None:
    stores = {}
    for key, data in STORES.items():
        store = db.scalar(select(Store).where(Store.user_id == user.id, Store.name == data["name"]))
        if not store:
            store = Store(user_id=user.id, **data)
            db.add(store)
            db.flush()
        stores[key] = store

    for receipt_data in RECEIPTS:
        store = stores[receipt_data["store"]]
        raw_text = "\n".join(line[0] for line in receipt_data["items"])
        if db.scalar(
            select(Receipt).where(
                Receipt.user_id == user.id, Receipt.store_id == store.id, Receipt.raw_text == raw_text
            )
        ):
            continue
        receipt = Receipt(
            user_id=user.id,
            store_id=store.id,
            purchased_at=receipt_data["purchased_at"],
            original_filename="seed-receipt.txt",
            raw_text=raw_text,
            share_prices_publicly=user.share_prices_publicly,
        )
        db.add(receipt)
        db.flush()
        for (line, name, group, brand, attributes, quantity, unit, unit_price, unit_price_unit,
             paid, regular, deal) in receipt_data["items"]:
            product = variant(db, user, name, group, brand, attributes)
            alias = canonical(line)
            if not db.scalar(
                select(ProductAlias).where(ProductAlias.user_id == user.id, ProductAlias.alias == alias)
            ):
                db.add(ProductAlias(user_id=user.id, normalized_product_id=product.id, alias=alias))
            db.add(
                ReceiptItem(
                    user_id=user.id,
                    receipt_id=receipt.id,
                    store_id=store.id,
                    normalized_product_id=product.id,
                    raw_item_name=name,
                    source_line=line,
                    price=paid,
                    regular_price=regular,
                    deal=deal,
                    quantity=quantity,
                    unit=unit,
                    unit_price=unit_price,
                    unit_price_unit=unit_price_unit,
                    purchased_at=receipt.purchased_at,
                    is_public=user.share_prices_publicly,
                )
            )
        db.flush()


def seed_database(engine: Engine, user_ids: list[str] | None = None) -> None:
    with sessionmaker(bind=engine)() as db:
        seed_for_user(db, seed_user(db, SEED_USER_ID, share=True))
        for user_id in user_ids or []:
            seed_for_user(db, seed_user(db, user_id, share=None))
        db.commit()


def run(engine: Engine, reset: bool = False, user_ids: list[str] | None = None) -> None:
    if reset:
        reset_database(engine)
    else:
        create_tables(engine)
    seed_database(engine, user_ids)


def main(argv: list[str] | None = None) -> None:
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument(
        "--reset",
        action="store_true",
        help="Drop all tables before recreating and seeding. Use only for local development.",
    )
    parser.add_argument(
        "--user-id",
        action="append",
        default=[],
        help="also seed a private copy of the demo receipts for this (Supabase) user id",
    )
    args = parser.parse_args(argv)

    from .db import engine

    run(engine, reset=args.reset, user_ids=args.user_id)
    print("Seeded grocery tracker database.")


if __name__ == "__main__":
    main()
