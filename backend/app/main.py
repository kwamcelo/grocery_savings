import re
from datetime import date, datetime
from difflib import SequenceMatcher
from typing import NamedTuple

import httpx
from fastapi import BackgroundTasks, Depends, FastAPI, File, HTTPException, UploadFile
from fastapi.middleware.cors import CORSMiddleware
from sqlalchemy import func, or_, select, update
from sqlalchemy.orm import Session, selectinload

from .auth import delete_supabase_user, get_current_user
from .db import Base, engine, get_db
from .migrations import run_lightweight_migrations
from .models import (
    NormalizedProduct,
    ProductAlias,
    ProductGroup,
    Receipt,
    ReceiptItem,
    Store,
    User,
)
from .schemas import (
    AccountRead,
    AccountSharingUpdate,
    Attributes,
    CommunityPriceSummary,
    CompareResult,
    CorrectedReceiptItem,
    DeleteAccountResponse,
    GeocodedLocation,
    MoveItemRequest,
    MoveItemResponse,
    NormalizationSuggestionRead,
    NormalizedProductRead,
    ParsedReceiptRead,
    PriceBasis,
    ProductGroupRead,
    ProductPriceComparison,
    ProductPriceHistory,
    ProductPurchaseRecord,
    ProductSearchCandidate,
    ProductSearchResponse,
    ProductStorePriceGroup,
    ReceiptPreviewResponse,
    ReceiptRead,
    SaveReceiptRequest,
    SearchResult,
    StoreLookup,
    StorePriceSummary,
    StoreRead,
)
from .services.ocr import extract_receipt_from_image, gemini_config_status
from .services.parser import parse_receipt_text
from .services.account import delete_local_account_data
from .services.receipt_files import claim_upload, record_upload, remove_file
from .services.storage import save_upload
from .services.geocoding import distance_km, geocode_address, geocode_store_by_id, maps_url
from .services import product_visibility


app = FastAPI(title="Grocery Receipt Price Tracker API")
AUTO_NORMALIZATION_THRESHOLD = 0.94
REVIEW_NORMALIZATION_THRESHOLD = 0.58


class ProductMatch(NamedTuple):
    product: NormalizedProduct
    score: float
    matched_on: str
    auto_match: bool

app.add_middleware(
    CORSMiddleware,
    allow_origins=["http://localhost:3000", "http://127.0.0.1:3000"],
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)


@app.on_event("startup")
def startup() -> None:
    Base.metadata.create_all(bind=engine)
    run_lightweight_migrations(engine)


@app.get("/health")
def health() -> dict[str, str]:
    return {"status": "ok"}


@app.get("/ocr/config")
def ocr_config() -> dict[str, str | bool | int]:
    return gemini_config_status()


@app.get("/account", response_model=AccountRead)
def get_account(current_user: User = Depends(get_current_user)) -> User:
    return current_user


@app.patch("/account/sharing", response_model=AccountRead)
def update_account_sharing(
    payload: AccountSharingUpdate,
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user),
) -> User:
    current_user.share_prices_publicly = payload.share_prices_publicly
    db.execute(
        update(Receipt)
        .where(Receipt.user_id == current_user.id)
        .values(share_prices_publicly=payload.share_prices_publicly)
    )
    db.execute(
        update(ReceiptItem)
        .where(ReceiptItem.user_id == current_user.id)
        .values(is_public=payload.share_prices_publicly)
    )
    db.commit()
    db.refresh(current_user)
    return current_user


@app.delete("/account", response_model=DeleteAccountResponse)
def delete_account(
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user),
) -> DeleteAccountResponse:
    # Files and rows first, the login last: a Supabase failure (5xx) leaves a login with
    # no data behind it, never data behind a deleted login (#12).
    user_id = current_user.id
    delete_local_account_data(db, current_user)
    auth_account_deleted = delete_supabase_user(user_id)
    return DeleteAccountResponse(deleted=True, auth_account_deleted=auth_account_deleted)


@app.get("/locations/geocode", response_model=GeocodedLocation)
def geocode_location(
    postal_code: str,
    _current_user: User = Depends(get_current_user),
) -> GeocodedLocation:
    try:
        result = geocode_address(postal_code)
    except httpx.HTTPError as exc:
        raise HTTPException(
            status_code=503,
            detail="Could not look up that location. Please try again.",
        ) from exc

    if not result:
        raise HTTPException(status_code=404, detail="Location not found.")

    return GeocodedLocation(latitude=result.latitude, longitude=result.longitude)


@app.get("/stores", response_model=list[StoreRead])
def list_stores(
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user),
) -> list[Store]:
    return list(
        db.scalars(
            select(Store)
            .where(or_(Store.user_id == current_user.id, Store.user_id.is_(None)))
            .order_by(Store.name.asc())
        )
    )


@app.get("/products", response_model=list[NormalizedProductRead])
def list_products(
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user),
) -> list[NormalizedProductRead]:
    return product_visibility.visible_product_list(db, current_user)


@app.get("/products/search", response_model=list[ProductSearchCandidate])
def search_products(
    q: str,
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user),
) -> list[ProductSearchCandidate]:
    query_tokens = query_terms(q)
    if not query_tokens:
        return []

    products = list(
        db.scalars(
            select(NormalizedProduct)
            .options(
                selectinload(NormalizedProduct.aliases),
                selectinload(NormalizedProduct.receipt_items),
            )
            .order_by(NormalizedProduct.name.asc())
        )
    )

    candidates = []
    for product in products:
        visible_items = [
            item
            for item in product.receipt_items
            if item.user_id == current_user.id
        ]
        if product.user_id != current_user.id and not visible_items:
            continue  # another user's product: never expose its name or aliases (#6)
        if product_matches_query(product, query_tokens, visible_items):
            candidates.append(to_product_candidate(product, visible_items))
    return sorted(
        candidates,
        key=lambda candidate: (
            candidate.lowest_observed_price is None,
            candidate.lowest_observed_price or 0,
            candidate.name,
        ),
    )


@app.get("/products/{product_id}/price-history", response_model=ProductPriceHistory)
def get_product_price_history(
    product_id: int,
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user),
) -> ProductPriceHistory:
    product = db.scalar(
        select(NormalizedProduct).where(NormalizedProduct.id == product_id)
    )
    if not product:
        raise HTTPException(status_code=404, detail="Product not found")

    rows = db.execute(
        select(ReceiptItem, Store)
        .join(Store, ReceiptItem.store_id == Store.id)
        .where(
            ReceiptItem.normalized_product_id == product_id,
            visible_item_filter(current_user),
        )
    ).all()
    if product.user_id != current_user.id and not rows:
        # Another user's product: don't reveal its name (#6).
        raise HTTPException(status_code=404, detail="Product not found")

    groups: dict[int, tuple[Store, list[ReceiptItem]]] = {}
    for item, store in rows:
        if store.id not in groups:
            groups[store.id] = (store, [])
        groups[store.id][1].append(item)

    store_groups = [
        to_store_price_group(store, items)
        for store, items in groups.values()
        if items
    ]
    store_groups.sort(key=lambda group: (group.lowest_observed_price, group.store_name))

    return ProductPriceHistory(
        product_id=product.id,
        product_name=product.name,
        stores=store_groups,
    )


def not_implemented(ticket: int) -> HTTPException:
    return HTTPException(
        status_code=501,
        detail=f"Not implemented yet (issue #{ticket}).",
    )


@app.get("/groups", response_model=list[ProductGroupRead])
def list_groups(
    q: str = "",
    db: Session = Depends(get_db),
    _current_user: User = Depends(get_current_user),
) -> list[ProductGroup]:
    """Shared catalog groups matching `q`, for the "move to another group" picker (#10)."""
    raise not_implemented(10)


@app.get("/search/products", response_model=ProductSearchResponse)
def find_products(
    q: str,
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user),
) -> ProductSearchResponse:
    """Product-first search, step 1 (#7): the user's products matching `q`."""
    raise not_implemented(7)


@app.get("/search/products/{product_id}/prices", response_model=ProductPriceComparison)
def compare_product_prices(
    product_id: int,
    lat: float | None = None,
    lng: float | None = None,
    radius_km: float | None = None,
    price_basis: PriceBasis = "paid",
    shelf_price: float | None = None,
    shelf_unit: str | None = None,
    shelf_text: str | None = None,
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user),
) -> ProductPriceComparison:
    """Product-first search, step 2 (#7): stores ranked for one product variant.

    `price_basis` is #8, `shelf_*` is #9, `lat`/`lng`/`radius_km` filtering of both
    private and community results is #11. The location is never stored.
    """
    raise not_implemented(7)


@app.post("/items/{item_id}/group", response_model=MoveItemResponse)
def move_item_to_group(
    item_id: int,
    payload: MoveItemRequest,
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user),
) -> MoveItemResponse:
    """Move one of the user's receipt items to another (or a new) group and record the
    user's alias for its line, so future receipts follow (#10)."""
    raise not_implemented(10)


@app.post("/receipts/upload", response_model=ReceiptPreviewResponse)
async def upload_receipt(
    file: UploadFile = File(...),
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user),
):
    if file.content_type and not (
        file.content_type.startswith("image/") or file.content_type == "application/pdf"
    ):
        raise HTTPException(status_code=400, detail="Please upload a receipt photo or PDF.")

    image_bytes = await file.read()
    saved_path = save_upload(file, image_bytes)
    try:
        raw_text, parsed_receipt = extract_receipt_from_image(
            image_bytes,
            mime_type=file.content_type,
        )
    except RuntimeError as exc:
        remove_file(saved_path)
        raise HTTPException(status_code=500, detail=str(exc)) from exc
    parsed = parsed_receipt or parse_receipt_text(raw_text)
    receipt_upload = record_upload(db, current_user.id, saved_path, file.filename, file.content_type)

    return ReceiptPreviewResponse(
        upload_id=receipt_upload.id,
        original_filename=file.filename,
        extracted_text=raw_text,
        parsed=to_parsed_receipt_response(parsed, db, current_user),
    )


@app.post("/receipts", response_model=ReceiptRead)
def save_receipt(
    payload: SaveReceiptRequest,
    background_tasks: BackgroundTasks,
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user),
) -> Receipt:
    if not payload.items:
        raise HTTPException(status_code=400, detail="At least one receipt item is required.")
    if payload.image_path is not None:
        raise HTTPException(status_code=400, detail="Reference the upload by its upload_id, not a file path.")
    receipt_upload = claim_upload(db, current_user.id, payload.upload_id) if payload.upload_id else None

    share_prices_publicly = current_user.share_prices_publicly
    store = get_or_create_store(
        db,
        payload.store_name,
        user_id=current_user.id,
        location_text=payload.store_location_text,
        chain=payload.store_chain,
        branch=payload.store_branch,
        lookup=payload.store_lookup,
    )
    receipt = Receipt(
        user_id=current_user.id,
        store_id=store.id,
        purchased_at=payload.purchased_at,
        original_filename=payload.original_filename,
        upload_id=receipt_upload.id if receipt_upload else None,
        raw_text=payload.raw_text,
        share_prices_publicly=share_prices_publicly,
    )
    db.add(receipt)
    db.flush()

    receipt_items = []
    for item in payload.items:
        item_name = item.name.strip()
        if not item_name:
            continue
        quantity, inferred_unit = parse_quantity(item.quantity)
        unit = item.unit.strip().lower() if item.unit else inferred_unit
        unit_price_unit = None
        if item.unit_price is not None:
            unit_price_unit = item.unit_price_unit.strip().lower() if item.unit_price_unit else unit
        normalized_product = resolve_product_for_saved_item(db, item, current_user)
        receipt_items.append(
            ReceiptItem(
                user_id=current_user.id,
                receipt_id=receipt.id,
                store_id=store.id,
                normalized_product_id=normalized_product.id,
                raw_item_name=item_name,
                source_line=item.source_line,
                price=item.price,
                regular_price=item.regular_price if item.regular_price is not None else item.price,
                deal=(item.deal or "").strip() or None,
                quantity=quantity,
                unit=unit,
                unit_price=item.unit_price,
                unit_price_unit=unit_price_unit,
                purchased_at=payload.purchased_at,
                is_public=share_prices_publicly,
            )
        )

    if not receipt_items:
        raise HTTPException(status_code=400, detail="At least one item name is required.")

    receipt.items = receipt_items

    db.commit()
    if store.location_text and store.latitude is None and store.longitude is None:
        background_tasks.add_task(geocode_store_by_id, store.id)
    return load_receipt(db, receipt.id, current_user)


@app.get("/receipts", response_model=list[ReceiptRead])
def list_receipts(
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user),
) -> list[Receipt]:
    return list(
        db.scalars(
            select(Receipt)
            .options(
                selectinload(Receipt.store),
                selectinload(Receipt.items).selectinload(ReceiptItem.normalized_product),
            )
            .where(Receipt.user_id == current_user.id)
            .order_by(Receipt.created_at.desc())
        )
    )


@app.get("/items/search", response_model=list[SearchResult])
def search_items(
    q: str,
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user),
) -> list[SearchResult]:
    product_ids = matching_product_ids(db, q)
    filters = [
        ReceiptItem.raw_item_name.ilike(f"%{q}%"),
        NormalizedProduct.name.ilike(f"%{q}%"),
    ]
    if product_ids:
        filters.append(ReceiptItem.normalized_product_id.in_(product_ids))

    rows = db.execute(
        select(ReceiptItem, Store)
        .join(Store, ReceiptItem.store_id == Store.id)
        .outerjoin(
            NormalizedProduct,
            ReceiptItem.normalized_product_id == NormalizedProduct.id,
        )
        .where(or_(*filters), visible_item_filter(current_user))
        .order_by(ReceiptItem.purchased_at.desc(), ReceiptItem.price.asc())
    ).all()
    return [to_search_result(item, store) for item, store in rows]


@app.get("/items/compare", response_model=CompareResult)
def compare_items(
    name: str,
    lat: float | None = None,
    lng: float | None = None,
    radius_km: float | None = None,
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user),
) -> CompareResult:
    product_ids = matching_product_ids(db, name)
    filters = [
        ReceiptItem.raw_item_name.ilike(f"%{name}%"),
        NormalizedProduct.name.ilike(f"%{name}%"),
    ]
    if product_ids:
        filters.append(ReceiptItem.normalized_product_id.in_(product_ids))

    rows = db.execute(
        select(ReceiptItem, Store)
        .join(Store, ReceiptItem.store_id == Store.id)
        .outerjoin(
            NormalizedProduct,
            ReceiptItem.normalized_product_id == NormalizedProduct.id,
        )
        .where(or_(*filters), visible_item_filter(current_user))
    ).all()
    community_rows = []
    if lat is not None and lng is not None and radius_km is not None and radius_km > 0:
        public_rows = db.execute(
            select(ReceiptItem, Store)
            .join(Store, ReceiptItem.store_id == Store.id)
            .outerjoin(
                NormalizedProduct,
                ReceiptItem.normalized_product_id == NormalizedProduct.id,
            )
            .where(
                or_(*filters),
                ReceiptItem.is_public.is_(True),
                ReceiptItem.user_id != current_user.id,
                Store.latitude.is_not(None),
                Store.longitude.is_not(None),
            )
        ).all()
        community_rows = [
            (item, store)
            for item, store in public_rows
            if distance_km(lat, lng, store.latitude, store.longitude) <= radius_km
        ]

    search_results = [to_search_result(item, store) for item, store in rows]
    search_results.sort(
        key=lambda result: (
            result.comparison_price is None,
            result.comparison_price or result.price,
            result.store_name,
        )
    )
    summaries = build_store_price_summaries(rows)

    return CompareResult(
        query=name,
        matches=search_results,
        by_store=summaries,
        community_prices=build_community_price_summaries(community_rows, lat, lng),
    )


def load_receipt(db: Session, receipt_id: int, user: User | None = None) -> Receipt:
    receipt = db.scalar(
        select(Receipt)
        .options(
            selectinload(Receipt.store),
            selectinload(Receipt.items).selectinload(ReceiptItem.normalized_product),
        )
        .where(Receipt.id == receipt_id)
    )
    if not receipt or (user and receipt.user_id != user.id):
        raise HTTPException(status_code=404, detail="Receipt not found")
    return receipt


def get_or_create_store(
    db: Session,
    name: str,
    user_id: str | None = None,
    location_text: str | None = None,
    chain: str | None = None,
    branch: str | None = None,
    lookup: StoreLookup | None = None,
) -> Store:
    """The user's store for a receipt. Still matched by name only; #5 replaces this with
    chain + branch matching (same chain within ~100 m = same branch)."""
    store_name = " ".join(name.split()).strip() or "Unknown Store"
    store = db.scalar(
        select(Store).where(
            func.lower(Store.name) == store_name.lower(),
            Store.user_id == user_id,
        )
    )
    if not store:
        store = Store(
            name=store_name,
            user_id=user_id,
            chain=" ".join((chain or "").split()) or store_name,
            branch=" ".join((branch or "").split()) or None,
        )
        db.add(store)
    if location_text and not store.location_text:
        store.location_text = location_text
    if (
        lookup
        and lookup.latitude is not None
        and lookup.longitude is not None
        and store.latitude is None
    ):
        store.latitude = lookup.latitude
        store.longitude = lookup.longitude
        store.address = lookup.address
        store.location_source = lookup.source
        store.geocoded_at = datetime.utcnow()
    db.flush()
    return store


def resolve_product_for_saved_item(
    db: Session,
    item: CorrectedReceiptItem,
    user: User,
) -> NormalizedProduct:
    """Which of the user's product variants a saved line belongs to.

    1. An explicit group (`group_id` or `group`): the user's variant with that group,
       brand and attributes, created if new; the line becomes the user's alias for it.
    2. Otherwise the user's own alias for the line.
    3. Otherwise the legacy name matching.
    """
    line = item.source_line or item.name
    if item.group_id is not None or (item.group and item.group.strip()):
        group = resolve_group(db, item.group_id, item.group)
        product = get_or_create_variant(db, user, group, item.brand, item.attributes, item.name)
        set_user_alias(db, user.id, product.id, line)
        return product

    for candidate in (line, item.name):
        product = product_for_user_alias(db, user.id, candidate)
        if product:
            return product

    return resolve_normalized_product_for_item(db, item, user)


def normalize_group_name(name: str) -> str:
    return canonical_alias(name)


def resolve_group(db: Session, group_id: int | None, group_name: str | None) -> ProductGroup:
    if group_id is not None:
        group = db.get(ProductGroup, group_id)
        if not group:
            raise HTTPException(status_code=404, detail="Group not found")
        return group
    return get_or_create_group(db, group_name or "")


def get_or_create_group(db: Session, name: str) -> ProductGroup:
    display_name = " ".join(name.split()).strip() or "Other"
    normalized = normalize_group_name(display_name) or "other"
    group = db.scalar(select(ProductGroup).where(ProductGroup.normalized_name == normalized))
    if not group:
        group = ProductGroup(name=display_name, normalized_name=normalized)
        db.add(group)
        db.flush()
    return group


def normalize_brand(brand: str | None) -> str | None:
    cleaned = canonical_alias(brand or "")
    return cleaned or None


def clean_attributes(attributes: Attributes | None) -> dict:
    """Drop empty values; false booleans count as absent ({"organic": false} == {})."""
    cleaned = {}
    for key, value in (attributes or {}).items():
        if value is None or value is False or (isinstance(value, str) and not value.strip()):
            continue
        cleaned[str(key).strip().lower()] = value.strip() if isinstance(value, str) else value
    return cleaned


def attribute_identity(attributes: Attributes | None) -> dict:
    return {
        key: value.lower() if isinstance(value, str) else value
        for key, value in clean_attributes(attributes).items()
    }


def get_or_create_variant(
    db: Session,
    user: User,
    group: ProductGroup,
    brand: str | None,
    attributes: Attributes | None,
    item_name: str,
) -> NormalizedProduct:
    brand_key = normalize_brand(brand)
    attributes_key = attribute_identity(attributes)
    for product in db.scalars(
        select(NormalizedProduct).where(
            NormalizedProduct.user_id == user.id,
            NormalizedProduct.group_id == group.id,
        )
    ):
        if normalize_brand(product.brand) == brand_key and attribute_identity(product.attributes) == attributes_key:
            return product

    product = NormalizedProduct(
        user_id=user.id,
        group_id=group.id,
        name=normalize_product_name(item_name),
        brand=" ".join((brand or "").split()) or None,
        attributes=clean_attributes(attributes) or None,
    )
    db.add(product)
    db.flush()
    return product


def product_for_user_alias(db: Session, user_id: str, raw_line: str) -> NormalizedProduct | None:
    alias = canonical_alias(raw_line)
    if not alias:
        return None
    return db.scalar(
        select(NormalizedProduct)
        .join(ProductAlias, ProductAlias.normalized_product_id == NormalizedProduct.id)
        .where(ProductAlias.user_id == user_id, ProductAlias.alias == alias)
    )


def set_user_alias(db: Session, user_id: str, product_id: int, raw_line: str) -> str:
    """Point the user's alias for this line at `product_id` (created or updated)."""
    alias = canonical_alias(raw_line)
    if not alias:
        return alias
    existing = db.scalar(
        select(ProductAlias).where(ProductAlias.user_id == user_id, ProductAlias.alias == alias)
    )
    if existing:
        existing.normalized_product_id = product_id
    else:
        db.add(ProductAlias(user_id=user_id, normalized_product_id=product_id, alias=alias))
    db.flush()
    return alias


def resolve_normalized_product_for_item(db: Session, item, user: User) -> NormalizedProduct:
    item_name = item.name.strip()

    if item.normalized_product_id and not item.reject_normalization_suggestion:
        product = product_visibility.visible_product(db, user, item.normalized_product_id)
        if product:
            product = own_variant_like(db, user, product)
            add_alias_if_missing(db, product.id, item_name, user.id)
            return product

    if not item.reject_normalization_suggestion:
        match = find_product_match(db, item_name, user)
        if match and match.auto_match:
            product = own_variant_like(db, user, match.product)
            add_alias_if_missing(db, product.id, item_name, user.id)
            return product

    return get_or_create_unmatched_product(db, item_name, user)


def own_variant_like(db: Session, user: User, product: NormalizedProduct) -> NormalizedProduct:
    """The product itself if it's the user's; for another user's shared product, the
    user's own variant with the same group, brand and attributes (#6: a line never lands
    in someone else's product; community prices line up through the shared group)."""
    if product.user_id == user.id:
        return product
    group = product.group or get_or_create_group(db, product.name)
    return get_or_create_variant(db, user, group, product.brand, product.attributes, product.name)


def get_or_create_unmatched_product(db: Session, raw_item_name: str, user: User) -> NormalizedProduct:
    product_name = normalize_product_name(raw_item_name)
    product = db.scalar(
        select(NormalizedProduct).where(
            NormalizedProduct.user_id == user.id,
            func.lower(NormalizedProduct.name) == product_name.lower(),
        )
    )
    if not product:
        group = get_or_create_group(db, product_name)
        product = NormalizedProduct(user_id=user.id, group_id=group.id, name=product_name)
        db.add(product)
        db.flush()

    add_alias_if_missing(db, product.id, raw_item_name, user.id)
    return product


def add_alias_if_missing(db: Session, product_id: int, raw_item_name: str, user_id: str) -> None:
    alias = canonical_alias(raw_item_name)
    if not alias:
        return
    existing = db.scalar(
        select(ProductAlias).where(ProductAlias.user_id == user_id, ProductAlias.alias == alias)
    )
    if not existing:
        db.add(ProductAlias(user_id=user_id, normalized_product_id=product_id, alias=alias))
        db.flush()


def find_product_match(db: Session, raw_item_name: str, user: User) -> ProductMatch | None:
    """Best match among the user's own products/aliases and others' shared products (#6)."""
    raw_alias = canonical_alias(raw_item_name)
    if not raw_alias:
        return None

    best: ProductMatch | None = None
    for product, candidate_strings in product_visibility.matchable_products(db, user):
        for candidate in candidate_strings:
            score = normalization_score(raw_alias, candidate)
            if not best or score > best.score:
                best = ProductMatch(
                    product=product,
                    score=score,
                    matched_on=candidate,
                    auto_match=score >= AUTO_NORMALIZATION_THRESHOLD,
                )

    if best and best.score >= REVIEW_NORMALIZATION_THRESHOLD:
        return best
    return None


def normalization_score(raw_alias: str, candidate: str) -> float:
    candidate_alias = canonical_alias(candidate)
    if not candidate_alias:
        return 0
    if raw_alias == candidate_alias:
        return 1

    raw_tokens = set(query_terms(raw_alias))
    candidate_tokens = set(query_terms(candidate_alias))
    overlap = len(raw_tokens & candidate_tokens) / max(len(raw_tokens | candidate_tokens), 1)
    sequence = SequenceMatcher(None, raw_alias, candidate_alias).ratio()
    abbreviation_bonus = 0.0
    if raw_tokens and candidate_tokens:
        candidate_initials = "".join(token[0] for token in candidate_tokens if token)
        raw_initials = "".join(token[0] for token in raw_tokens if token)
        if raw_initials and raw_initials in candidate_initials:
            abbreviation_bonus = 0.08

    return min(1.0, max(sequence, overlap) + abbreviation_bonus)


def matching_product_ids(db: Session, query: str) -> list[int]:
    canonical = canonical_alias(query)
    return list(
        db.scalars(
            select(ProductAlias.normalized_product_id).where(
                or_(
                    ProductAlias.alias.ilike(f"%{canonical}%"),
                    ProductAlias.alias.ilike(f"%{query.lower()}%"),
                )
            )
        )
    )


def parse_quantity(quantity_text: str | None) -> tuple[float | None, str | None]:
    if not quantity_text:
        return None, None
    match = re.match(r"(?P<quantity>\d+(?:\.\d+)?)\s?(?P<unit>[a-zA-Z]+)?", quantity_text)
    if not match:
        return None, quantity_text
    unit = match.group("unit")
    return float(match.group("quantity")), unit.lower() if unit else None


def normalize_product_name(raw_item_name: str) -> str:
    cleaned = re.sub(r"\b\d+(?:\.\d+)?\s?(?:kg|g|lb|lbs|oz|l|ml|ct|x)\b", "", raw_item_name, flags=re.I)
    cleaned = re.sub(r"\s+", " ", cleaned).strip()
    return cleaned.title() or raw_item_name.title()


def canonical_alias(value: str) -> str:
    return re.sub(r"[^a-z0-9]+", " ", value.lower()).strip()


def visible_item_filter(user: User):
    return ReceiptItem.user_id == user.id


def build_store_price_summaries(
    rows: list[tuple[ReceiptItem, Store]],
) -> list[StorePriceSummary]:
    grouped: dict[int, tuple[Store, list[ReceiptItem]]] = {}
    for item, store in rows:
        if store.id not in grouped:
            grouped[store.id] = (store, [])
        grouped[store.id][1].append(item)

    summaries = []
    for store, items in grouped.values():
        unit_comparisons = [
            comparison
            for item in items
            if (comparison := calculate_unit_comparison(item)).comparison_price is not None
        ]
        prices = [item.price for item in items]
        if unit_comparisons:
            lowest_unit = min(unit_comparisons, key=lambda comparison: comparison.comparison_price or 0)
            summaries.append(
                StorePriceSummary(
                    store_name=store.name,
                    lowest_price=round(min(prices), 2),
                    highest_price=round(max(prices), 2),
                    average_price=round(sum(prices) / len(prices), 2),
                    observations=len(items),
                    lowest_unit_price=lowest_unit.unit_price,
                    lowest_unit_price_label=lowest_unit.unit_price_label,
                    comparison_price=lowest_unit.comparison_price or min(prices),
                    comparison_basis=lowest_unit.comparison_basis,
                    comparison_reliable=True,
                )
            )
        else:
            lowest_total = min(prices)
            summaries.append(
                StorePriceSummary(
                    store_name=store.name,
                    lowest_price=round(lowest_total, 2),
                    highest_price=round(max(prices), 2),
                    average_price=round(sum(prices) / len(prices), 2),
                    observations=len(items),
                    comparison_price=round(lowest_total, 2),
                    comparison_basis="total",
                    comparison_reliable=False,
                    comparison_warning="Missing quantity or unit; comparing total item price.",
                )
            )

    summaries.sort(key=lambda summary: (summary.comparison_price, summary.store_name))
    return summaries


def build_community_price_summaries(
    rows: list[tuple[ReceiptItem, Store]],
    latitude: float | None,
    longitude: float | None,
) -> list[CommunityPriceSummary]:
    grouped: dict[tuple[int, int | None], tuple[Store, list[ReceiptItem]]] = {}
    for item, store in rows:
        key = (store.id, item.normalized_product_id)
        if key not in grouped:
            grouped[key] = (store, [])
        grouped[key][1].append(item)

    summaries = []
    for store, items in grouped.values():
        most_recent = max(items, key=lambda item: item.purchased_at or date.min)
        comparison = calculate_unit_comparison(most_recent)
        comparison_price = (
            comparison.comparison_price
            if comparison.comparison_price is not None
            else most_recent.price
        )
        summaries.append(
            CommunityPriceSummary(
                product_name=most_recent.name,
                store_name=store.name,
                price=round(most_recent.price, 2),
                unit_price=comparison.unit_price,
                unit_price_label=comparison.unit_price_label,
                comparison_price=round(comparison_price, 2),
                comparison_basis=comparison.comparison_basis,
                comparison_reliable=comparison.reliable,
                comparison_warning=comparison.warning,
                seen_at=most_recent.purchased_at,
                observations=len(items),
                distance_km=round(
                    distance_km(latitude, longitude, store.latitude, store.longitude),
                    1,
                )
                if (
                    latitude is not None
                    and longitude is not None
                    and store.latitude is not None
                    and store.longitude is not None
                )
                else 0,
                maps_url=maps_url(store.latitude, store.longitude)
                if store.latitude is not None and store.longitude is not None
                else "",
            )
        )

    summaries.sort(
        key=lambda summary: (
            not summary.comparison_reliable,
            summary.comparison_price,
            summary.store_name,
        )
    )
    return summaries


class UnitComparison:
    def __init__(
        self,
        unit_price: float | None,
        unit_price_label: str | None,
        comparison_price: float | None,
        comparison_basis: str,
        reliable: bool,
        warning: str | None,
    ) -> None:
        self.unit_price = unit_price
        self.unit_price_label = unit_price_label
        self.comparison_price = comparison_price
        self.comparison_basis = comparison_basis
        self.reliable = reliable
        self.warning = warning


def calculate_unit_comparison(item: ReceiptItem) -> UnitComparison:
    if item.unit_price is not None and item.unit_price > 0 and item.unit_price_unit:
        normalized_unit_price = normalize_explicit_unit_price(
            item.unit_price,
            item.unit_price_unit,
        )
        if normalized_unit_price:
            comparison_price, unit, label = normalized_unit_price
            return UnitComparison(
                round(comparison_price, 2),
                label,
                round(comparison_price, 2),
                f"unit:{unit}",
                True,
                None,
            )

    if not item.quantity or item.quantity <= 0:
        return UnitComparison(
            None,
            None,
            None,
            "total",
            False,
            "Missing quantity; comparing total item price.",
        )
    if not item.unit:
        return UnitComparison(
            None,
            None,
            None,
            "total",
            False,
            "Missing unit; comparing total item price.",
        )

    normalized = normalize_unit(item.unit)
    if not normalized:
        return UnitComparison(
            None,
            None,
            None,
            "total",
            False,
            f"Unsupported unit '{item.unit}'; comparing total item price.",
        )

    quantity, unit, label = normalized
    base_quantity = item.quantity * quantity
    if base_quantity <= 0:
        return UnitComparison(
            None,
            None,
            None,
            "total",
            False,
            "Invalid quantity; comparing total item price.",
        )

    unit_price = round(item.price / base_quantity, 2)
    return UnitComparison(unit_price, label, unit_price, f"unit:{unit}", True, None)


def normalize_explicit_unit_price(
    unit_price: float,
    unit: str,
) -> tuple[float, str, str] | None:
    normalized = normalize_unit(unit)
    if not normalized:
        return None

    unit_quantity, canonical_unit, label = normalized
    return unit_price / unit_quantity, canonical_unit, label


def normalize_unit(unit: str) -> tuple[float, str, str] | None:
    normalized = unit.strip().lower()
    normalized = normalized.rstrip(".")
    unit_map = {
        "kg": (1.0, "kg", "per kg"),
        "kilogram": (1.0, "kg", "per kg"),
        "kilograms": (1.0, "kg", "per kg"),
        "g": (0.001, "kg", "per kg"),
        "gram": (0.001, "kg", "per kg"),
        "grams": (0.001, "kg", "per kg"),
        "100g": (0.1, "kg", "per kg"),
        "lb": (0.453592, "kg", "per kg"),
        "lbs": (0.453592, "kg", "per kg"),
        "pound": (0.453592, "kg", "per kg"),
        "pounds": (0.453592, "kg", "per kg"),
        "oz": (0.0283495, "kg", "per kg"),
        "ounce": (0.0283495, "kg", "per kg"),
        "ounces": (0.0283495, "kg", "per kg"),
        "l": (1.0, "l", "per L"),
        "liter": (1.0, "l", "per L"),
        "liters": (1.0, "l", "per L"),
        "litre": (1.0, "l", "per L"),
        "litres": (1.0, "l", "per L"),
        "ml": (0.001, "l", "per L"),
        "milliliter": (0.001, "l", "per L"),
        "milliliters": (0.001, "l", "per L"),
        "ct": (1.0, "item", "per item"),
        "count": (1.0, "item", "per item"),
        "item": (1.0, "item", "per item"),
        "items": (1.0, "item", "per item"),
        "each": (1.0, "item", "per item"),
        "ea": (1.0, "item", "per item"),
    }
    return unit_map.get(normalized)


def to_search_result(item: ReceiptItem, store: Store) -> SearchResult:
    comparison = calculate_unit_comparison(item)
    comparison_price = comparison.comparison_price if comparison.comparison_price is not None else item.price
    return SearchResult(
        item_id=item.id,
        raw_item_name=item.raw_item_name,
        name=item.name,
        normalized_product_name=item.normalized_product_name,
        quantity=item.quantity,
        unit=item.unit,
        source_unit_price=item.unit_price,
        source_unit_price_unit=item.unit_price_unit,
        price=item.price,
        unit_price=comparison.unit_price,
        unit_price_label=comparison.unit_price_label,
        comparison_price=round(comparison_price, 2),
        comparison_basis=comparison.comparison_basis,
        comparison_reliable=comparison.reliable,
        comparison_warning=comparison.warning,
        store_id=store.id,
        store_name=store.name,
        purchased_at=item.purchased_at,
        receipt_id=item.receipt_id,
    )


def to_product_candidate(
    product: NormalizedProduct,
    visible_items: list[ReceiptItem],
) -> ProductSearchCandidate:
    purchases = visible_items
    sorted_by_recent = sorted(
        purchases,
        key=lambda item: item.purchased_at or date.min,
        reverse=True,
    )
    return ProductSearchCandidate(
        product_id=product.id,
        name=product.name,
        category=product.category,
        aliases=sorted(alias.alias for alias in product.aliases),
        matched_raw_item_names=sorted({item.raw_item_name for item in purchases}),
        lowest_observed_price=round(min((item.price for item in purchases), default=0), 2)
        if purchases
        else None,
        most_recent_observed_price=round(sorted_by_recent[0].price, 2)
        if sorted_by_recent
        else None,
        last_purchased_at=sorted_by_recent[0].purchased_at if sorted_by_recent else None,
    )


def to_store_price_group(store: Store, items: list[ReceiptItem]) -> ProductStorePriceGroup:
    purchases_by_price = sorted(items, key=lambda item: (item.price, item.purchased_at or ""))
    purchases_by_recent = sorted(
        items,
        key=lambda item: item.purchased_at or date.min,
        reverse=True,
    )
    most_recent = purchases_by_recent[0]
    return ProductStorePriceGroup(
        store_id=store.id,
        store_name=store.name,
        lowest_observed_price=round(purchases_by_price[0].price, 2),
        most_recent_observed_price=round(most_recent.price, 2),
        last_purchased_at=most_recent.purchased_at,
        purchases=[
            ProductPurchaseRecord(
                item_id=item.id,
                receipt_id=item.receipt_id,
                raw_item_name=item.raw_item_name,
                price=round(item.price, 2),
                unit_price=item.unit_price,
                unit_price_unit=item.unit_price_unit,
                quantity=item.quantity,
                unit=item.unit,
                purchased_at=item.purchased_at,
            )
            for item in purchases_by_price
        ],
    )


def product_matches_query(
    product: NormalizedProduct,
    tokens: list[str],
    visible_items: list[ReceiptItem],
) -> bool:
    searchable_parts = [product.name]
    searchable_parts.extend(alias.alias for alias in product.aliases)
    searchable_parts.extend(item.raw_item_name for item in visible_items)
    searchable_text = " ".join(canonical_alias(part) for part in searchable_parts)
    searchable_tokens = set(query_terms(searchable_text))
    return all(token in searchable_tokens or token in searchable_text for token in tokens)


def query_terms(value: str) -> list[str]:
    terms = canonical_alias(value).split()
    return [singularize(term) for term in terms if term]


def singularize(term: str) -> str:
    if len(term) > 3 and term.endswith("es"):
        return term[:-2]
    if len(term) > 3 and term.endswith("s"):
        return term[:-1]
    return term


def to_parsed_receipt_response(parsed, db: Session | None = None, user: User | None = None) -> ParsedReceiptRead:
    return ParsedReceiptRead(
        store_name=parsed.store_name,
        store_location_text=parsed.store_location_text,
        purchased_at=parsed.purchased_at,
        items=[
            {
                "line": item.line,
                "name": item.name,
                "quantity": item.quantity,
                "unit": item.unit,
                "unit_price": item.unit_price,
                "unit_price_unit": item.unit_price_unit,
                "price": item.price,
                "normalization_suggestion": to_normalization_suggestion(
                    find_product_match(db, item.name, user) if db and user else None
                ),
            }
            for item in parsed.items
        ],
    )


def to_normalization_suggestion(match: ProductMatch | None) -> NormalizationSuggestionRead | None:
    if not match:
        return None
    return NormalizationSuggestionRead(
        product_id=match.product.id,
        product_name=match.product.name,
        score=round(match.score, 2),
        matched_on=match.matched_on,
        auto_match=match.auto_match,
    )
