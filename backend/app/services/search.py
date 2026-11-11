"""Product-first search (#7): find my product variants, then rank stores for one of them.

Step 1, `find_products`: the user's own products whose name, group name or (the user's)
aliases match the query, normalising case, punctuation and simple plurals.

Step 2, `compare_product_prices`: for one of the user's products, every store's price,
split into the response sections of `ProductPriceComparison`:

- exact / same_group: one entry per (store, variant, unit basis); the headline is the
  most recent observation's unit price, ranked by unit basis then ascending headline;
- cant_compare: total-only observations (no usable quantity/unit), never ranked;
- community: other users' publicly shared prices in the same group, near the search
  location; a separate query path from the user's own rows.

Extension points for later tickets:
- #8 price basis: `unit_price(item, total)` takes the line total to divide, so the regular
  unit price is `unit_price(item, item.regular_price)`; `headline_for()` picks which one
  ranks.
- #9 shelf price: post-process the ranked entries in `compare_product_prices` (each entry
  carries `unit_basis` and `headline_unit_price`).
- #11 location: `SearchLocation` is already passed in; filter the private rows by
  `within_radius()` and move stores without coordinates to `distance_unknown`, and set
  `distance_km` via `distance_to()` as the community path does.
"""

import re
from collections import Counter
from dataclasses import dataclass
from datetime import date

from sqlalchemy import select
from sqlalchemy.orm import Session, selectinload

from ..models import NormalizedProduct, ReceiptItem, Store, User
from ..schemas import (
    PriceBasis,
    PriceObservation,
    ProductCandidate,
    ProductPriceComparison,
    ProductSearchResponse,
    StorePrice,
    UnitBasis,
)
from .geocoding import distance_km


# A printed unit price explains the paid total when quantity x unit price is within this
# of the total (line totals are rounded to the cent). Otherwise a deal changed the price
# and the unit price is the total divided by the quantity.
CENT_TOLERANCE = 0.011

# Which bases rank first when no other order applies.
BASIS_ORDER: tuple[UnitBasis, ...] = ("kg", "l", "item")

# unit -> (amount of the basis in one unit, basis)
UNITS: dict[str, tuple[float, UnitBasis]] = {
    **dict.fromkeys(("kg", "kgs", "kilo", "kilos", "kilogram", "kilograms"), (1.0, "kg")),
    **dict.fromkeys(("g", "gr", "gram", "grams"), (0.001, "kg")),
    "100g": (0.1, "kg"),
    **dict.fromkeys(("lb", "lbs", "pound", "pounds"), (0.453592, "kg")),
    **dict.fromkeys(("oz", "ounce", "ounces"), (0.0283495, "kg")),
    **dict.fromkeys(("l", "liter", "liters", "litre", "litres"), (1.0, "l")),
    **dict.fromkeys(("ml", "milliliter", "milliliters", "millilitre", "millilitres"), (0.001, "l")),
    **dict.fromkeys(("ct", "count", "item", "items", "each", "ea", "pc", "pcs", "pk"), (1.0, "item")),
}


@dataclass(frozen=True)
class SearchLocation:
    """Where the shopper is searching from. A request parameter only, never stored."""

    latitude: float
    longitude: float
    radius_km: float


# ---------------------------------------------------------------- text matching


def canonical(text: str | None) -> str:
    return re.sub(r"[^a-z0-9]+", " ", (text or "").lower()).strip()


def singular(term: str) -> str:
    """Simple English plurals: berries -> berry, tomatoes -> tomato, peaches -> peach,
    apples -> apple. Applied to both the query and the searched text."""
    if len(term) <= 3:
        return term
    if term.endswith("ies"):
        return term[:-3] + "y"
    if term.endswith(("oes", "ches", "shes", "xes", "zes", "sses")):
        return term[:-2]
    if term.endswith("s") and not term.endswith(("ss", "us", "is")):
        return term[:-1]
    return term


def terms(text: str | None) -> list[str]:
    return [singular(term) for term in canonical(text).split()]


def term_matches(query_term: str, searchable: set[str]) -> bool:
    """Whole term, or a prefix of at least three letters (so "tom" finds tomatoes while
    typing; one- and two-letter terms must match whole)."""
    if query_term in searchable:
        return True
    return len(query_term) >= 3 and any(term.startswith(query_term) for term in searchable)


def matches(query_terms: list[str], texts: list[str | None]) -> bool:
    searchable = {term for text in texts for term in terms(text)}
    return all(term_matches(term, searchable) for term in query_terms)


# ---------------------------------------------------------------- step 1


def find_products(db: Session, user: User, query: str) -> ProductSearchResponse:
    query_terms = terms(query)
    if not query_terms:
        return ProductSearchResponse(query=query, products=[])

    products = db.scalars(
        select(NormalizedProduct)
        .options(
            selectinload(NormalizedProduct.group),
            selectinload(NormalizedProduct.aliases),
            selectinload(NormalizedProduct.receipt_items),
        )
        .where(NormalizedProduct.user_id == user.id)
    )

    ranked = []
    for product in products:
        my_items = [item for item in product.receipt_items if item.user_id == user.id]
        if not my_items:
            continue
        my_aliases = [alias.alias for alias in product.aliases if alias.user_id == user.id]
        if not matches(query_terms, [product.name, product.group_name, *my_aliases]):
            continue
        group_match = matches(query_terms, [product.group_name])
        candidate = to_candidate(product, my_items)
        ranked.append(((not group_match, -candidate.observations, candidate.name.lower()), candidate))

    ranked.sort(key=lambda pair: pair[0])
    return ProductSearchResponse(query=query, products=[candidate for _, candidate in ranked])


def to_candidate(product: NormalizedProduct, items: list[ReceiptItem], is_own: bool = True) -> ProductCandidate:
    dates = [item.purchased_at for item in items if item.purchased_at]
    return ProductCandidate(
        product_id=product.id,
        name=product.name,
        group_id=product.group_id or 0,
        group_name=product.group_name or product.name,
        brand=product.brand,
        attributes=dict(product.attributes or {}),
        is_own=is_own,
        observations=len(items),
        last_purchased_at=max(dates) if dates else None,
    )


# ---------------------------------------------------------------- unit prices


def unit_price(item: ReceiptItem, total: float | None) -> tuple[UnitBasis, float] | None:
    """The line's price per kg / L / item, from `total` (the paid price; #8 passes the
    regular price). None when the line has no usable quantity/unit (total-only)."""
    if total is None:
        return None

    computed = None
    if item.quantity and item.quantity > 0 and item.unit and (unit := UNITS.get(unit_key(item.unit))):
        amount = item.quantity * unit[0]
        computed = (unit[1], total / amount, amount)

    printed = None
    if item.unit_price and item.unit_price > 0 and item.unit_price_unit and (
        unit := UNITS.get(unit_key(item.unit_price_unit))
    ):
        printed = (unit[1], item.unit_price / unit[0])

    if computed and printed and computed[0] == printed[0]:
        basis, per_basis, amount = computed
        # The printed rate is exact; the total is rounded. Use it unless a deal changed
        # what was paid (2 @ $1.99, 2 for $2.99 -> $1.50 each).
        value = printed[1] if abs(amount * printed[1] - total) <= CENT_TOLERANCE else per_basis
        return basis, round(value, 4)
    if printed:
        return printed[0], round(printed[1], 4)
    if computed:
        return computed[0], round(computed[1], 4)
    return None


def unit_key(unit: str) -> str:
    return unit.strip().lower().rstrip(".")


# ---------------------------------------------------------------- step 2


@dataclass
class Row:
    item: ReceiptItem
    store: Store
    product: NormalizedProduct
    paid: tuple[UnitBasis, float] | None


def compare_product_prices(
    db: Session,
    user: User,
    product_id: int,
    *,
    location: SearchLocation | None = None,
    price_basis: PriceBasis = "paid",
) -> ProductPriceComparison | None:
    """Stores ranked for one of the user's products; None if it isn't theirs.

    `price_basis` is accepted for #8 and not applied yet: headlines are paid prices.
    """
    searched = db.scalar(
        select(NormalizedProduct)
        .options(selectinload(NormalizedProduct.group), selectinload(NormalizedProduct.receipt_items))
        .where(NormalizedProduct.id == product_id, NormalizedProduct.user_id == user.id)
    )
    if not searched:
        return None

    own_rows = my_group_rows(db, user, searched)
    exact = [row for row in own_rows if row.product.id == searched.id]
    others = [row for row in own_rows if row.product.id != searched.id]

    exact_entries = store_prices(exact, searched)
    same_group_entries = store_prices(others, searched)
    ranked_exact = [entry for entry in exact_entries if entry.unit_basis]
    ranked_same_group = [entry for entry in same_group_entries if entry.unit_basis]
    cant_compare = [entry for entry in exact_entries + same_group_entries if not entry.unit_basis]
    cant_compare.sort(key=lambda entry: (bool(entry.tags), *most_recent_first(entry.most_recent)))

    basis_rank = basis_order(ranked_exact or ranked_same_group)
    community = []
    if location:
        community = [
            entry
            for entry in store_prices(community_group_rows(db, user, searched, location), searched, location)
            if entry.unit_basis
        ]

    my_items = [item for item in searched.receipt_items if item.user_id == user.id]
    return ProductPriceComparison(
        product=to_candidate(searched, my_items),
        price_basis="paid",
        location_applied=location is not None,
        radius_km=location.radius_km if location else None,
        exact=rank(ranked_exact, basis_rank),
        same_group=rank(ranked_same_group, basis_rank),
        cant_compare=cant_compare,
        distance_unknown=[],
        community=rank(community, basis_rank),
    )


def group_filter(searched: NormalizedProduct):
    if searched.group_id is None:
        return NormalizedProduct.id == searched.id
    return NormalizedProduct.group_id == searched.group_id


def my_group_rows(db: Session, user: User, searched: NormalizedProduct) -> list[Row]:
    """The user's own receipt lines for every variant they own in the searched group."""
    rows = db.execute(
        select(ReceiptItem, Store, NormalizedProduct)
        .join(Store, ReceiptItem.store_id == Store.id)
        .join(NormalizedProduct, ReceiptItem.normalized_product_id == NormalizedProduct.id)
        .options(selectinload(NormalizedProduct.group))
        .where(
            ReceiptItem.user_id == user.id,
            NormalizedProduct.user_id == user.id,
            group_filter(searched),
        )
    ).all()
    return [Row(item, store, product, unit_price(item, item.price)) for item, store, product in rows]


def community_group_rows(
    db: Session, user: User, searched: NormalizedProduct, location: SearchLocation
) -> list[Row]:
    """Other users' publicly shared lines in the searched group, within the radius.
    Deliberately separate from `my_group_rows`: is_public AND not the current user."""
    rows = db.execute(
        select(ReceiptItem, Store, NormalizedProduct)
        .join(Store, ReceiptItem.store_id == Store.id)
        .join(NormalizedProduct, ReceiptItem.normalized_product_id == NormalizedProduct.id)
        .options(selectinload(NormalizedProduct.group))
        .where(
            ReceiptItem.is_public.is_(True),
            ReceiptItem.user_id != user.id,
            group_filter(searched),
            Store.latitude.is_not(None),
            Store.longitude.is_not(None),
        )
    ).all()
    return [
        Row(item, store, product, unit_price(item, item.price))
        for item, store, product in rows
        if within_radius(store, location)
    ]


def distance_to(store: Store, location: SearchLocation | None) -> float | None:
    if location is None or store.latitude is None or store.longitude is None:
        return None
    return round(distance_km(location.latitude, location.longitude, store.latitude, store.longitude), 2)


def within_radius(store: Store, location: SearchLocation) -> bool:
    distance = distance_to(store, location)
    return distance is not None and distance <= location.radius_km


def store_prices(
    rows: list[Row], searched: NormalizedProduct, location: SearchLocation | None = None
) -> list[StorePrice]:
    """One entry per (store, variant, unit basis); total-only lines get basis None."""
    grouped: dict[tuple[int, int, str | None], list[Row]] = {}
    for row in rows:
        basis = row.paid[0] if row.paid else None
        grouped.setdefault((row.store.id, row.product.id, basis), []).append(row)
    return [store_price(group, searched, location) for group in grouped.values()]


def store_price(rows: list[Row], searched: NormalizedProduct, location: SearchLocation | None) -> StorePrice:
    rows = sorted(rows, key=lambda row: (row.item.purchased_at or date.min, row.item.id), reverse=True)
    latest = rows[0]
    store, product = latest.store, latest.product
    priced = [row for row in rows if row.paid]
    lowest = min(priced, key=lambda row: row.paid[1]) if priced else None
    return StorePrice(
        store_id=store.id,
        store_name=store.name,
        chain=store.chain or store.name,
        branch=store.branch,
        address=store.address or store.location_text,
        distance_km=distance_to(store, location),
        product_id=product.id,
        product_name=product.name,
        group_name=product.group_name or product.name,
        brand=product.brand,
        attributes=dict(product.attributes or {}),
        tags=variant_tags(product, searched),
        unit_basis=latest.paid[0] if latest.paid else None,
        headline_unit_price=headline_for(latest),
        paid_unit_price=latest.paid[1] if latest.paid else None,
        lowest_unit_price=lowest.paid[1] if lowest else None,
        lowest_purchased_at=lowest.item.purchased_at if lowest else None,
        most_recent=observation(latest.item),
        item_ids=[row.item.id for row in rows],
        observations=len(rows),
    )


def headline_for(row: Row) -> float | None:
    """The price that ranks: the paid unit price (#8 adds the regular-price basis)."""
    return row.paid[1] if row.paid else None


def observation(item: ReceiptItem) -> PriceObservation:
    return PriceObservation(
        item_id=item.id,
        receipt_id=item.receipt_id,
        raw_item_name=item.raw_item_name,
        price=item.price,
        quantity=item.quantity,
        unit=item.unit,
        purchased_at=item.purchased_at,
    )


def most_recent_first(observed: PriceObservation) -> tuple:
    return (-(observed.purchased_at or date.min).toordinal(), -observed.item_id)


def basis_order(entries: list[StorePrice]) -> dict[str, int]:
    """Bases most common among `entries` first, then the default order."""
    counts = Counter(entry.unit_basis for entry in entries)
    ordered = sorted(BASIS_ORDER, key=lambda basis: (-counts[basis], BASIS_ORDER.index(basis)))
    return {basis: index for index, basis in enumerate(ordered)}


def rank(entries: list[StorePrice], basis_rank: dict[str, int]) -> list[StorePrice]:
    """Grouped by unit basis, then ascending headline price. Never by distance."""
    return sorted(
        entries,
        key=lambda entry: (
            basis_rank.get(entry.unit_basis or "", len(basis_rank)),
            entry.headline_unit_price,
            entry.store_name.lower(),
        ),
    )


# ---------------------------------------------------------------- variant tags


def variant_tags(product: NormalizedProduct, searched: NormalizedProduct) -> list[str]:
    """How `product` differs from the searched variant, e.g. ["organic"] for organic
    tomatoes next to conventional ones, ["conventional"] the other way round, or the
    brand / attribute values it adds ("Canada Dry", "on the vine", "355 ml")."""
    if product.id == searched.id:
        return []
    mine, theirs = identity(product.attributes), identity(searched.attributes)
    tags: list[str] = []

    if "organic" in mine and "organic" not in theirs:
        tags.append("organic")
    elif "organic" in theirs and "organic" not in mine:
        tags.append("conventional")

    if canonical(product.brand) != canonical(searched.brand):
        tags.append(product.brand or "no brand")

    size = size_tag(mine)
    if size and size != size_tag(theirs):
        tags.append(size)

    for key, value in mine.items():
        if key in ("organic", "size", "size_unit") or theirs.get(key) == value:
            continue
        tags.append(key.replace("_", " ") if value is True else str(product.attributes.get(key)))
    return tags


def identity(attributes: dict | None) -> dict:
    """Attributes as variant identity: false/empty values count as absent."""
    return {
        str(key).lower(): value.strip().lower() if isinstance(value, str) else value
        for key, value in (attributes or {}).items()
        if value not in (None, False, "") and not (isinstance(value, str) and not value.strip())
    }


def size_tag(attributes: dict) -> str | None:
    size = attributes.get("size")
    if size is None:
        return None
    if isinstance(size, float) and size.is_integer():
        size = int(size)
    return f"{size} {attributes.get('size_unit') or ''}".strip()
