"""Request/response shapes. Mirrored as TypeScript types in frontend/lib/api.ts.

Shapes marked "(#N)" belong to ticket N of the product-first spec
(docs/specs/product-first-price-comparison.md). Fields with defaults on existing shapes
were added for those tickets; until a ticket lands they may stay at their defaults.
"""

from datetime import date, datetime
from typing import Literal

from pydantic import BaseModel, ConfigDict, Field


# Variant attributes, e.g. {"organic": true, "size": 355, "size_unit": "ml", "variety": "red"}.
Attributes = dict[str, str | int | float | bool | None]

# Unit basis every comparable price is normalised to: per kg, per L, or per item.
UnitBasis = Literal["kg", "l", "item"]

# How unit prices are ranked: from the price actually paid (default) or the regular price.
PriceBasis = Literal["paid", "regular"]

# How a store's location was found: printed address, store-name lookup, or not at all.
LocationSource = Literal["address", "name", "none"]


class AccountRead(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: str
    email: str | None
    display_name: str | None
    share_prices_publicly: bool
    created_at: datetime


class AccountSharingUpdate(BaseModel):
    share_prices_publicly: bool


class DeleteAccountResponse(BaseModel):
    deleted: bool
    auth_account_deleted: bool


class StoreRead(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: int
    user_id: str | None
    name: str
    chain: str | None = None  # (#5)
    branch: str | None = None  # (#5)
    location_text: str | None
    address: str | None = None  # (#5) geocoded address
    location_source: str | None = None  # (#5) "address" | "name" | None
    latitude: float | None
    longitude: float | None
    geocoded_at: datetime | None
    maps_place_id: str | None
    created_at: datetime


class GeocodedLocation(BaseModel):
    latitude: float
    longitude: float


class ProductGroupRead(BaseModel):
    """A shared catalog group (#10 picker, #4 upload editing)."""

    model_config = ConfigDict(from_attributes=True)

    id: int
    name: str


class ProductAliasRead(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: int
    normalized_product_id: int
    alias: str
    created_at: datetime


class NormalizedProductRead(BaseModel):
    """GET /products. #6 limits it to the user's products plus publicly shared ones."""

    model_config = ConfigDict(from_attributes=True)

    id: int
    user_id: str | None = None
    name: str
    group_id: int | None = None
    group_name: str | None = None
    brand: str | None = None
    attributes: Attributes | None = None
    category: str | None
    created_at: datetime
    aliases: list[ProductAliasRead] = []


class ReceiptItemRead(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: int
    user_id: str | None
    receipt_id: int
    store_id: int
    normalized_product_id: int | None
    product_group_id: int | None = None
    group_name: str | None = None
    brand: str | None = None
    attributes: Attributes = {}
    raw_item_name: str
    source_line: str | None = None
    name: str
    normalized_product_name: str | None
    quantity: float | None
    unit: str | None
    unit_price: float | None
    unit_price_unit: str | None
    price: float
    regular_price: float | None = None
    deal: str | None = None
    purchased_at: date | None
    is_public: bool


class ReceiptRead(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: int
    user_id: str | None
    store_id: int
    store_name: str
    store_chain: str | None = None
    purchased_at: date | None
    original_filename: str | None
    image_path: str | None = None  # deprecated; #12 replaces it with upload_id
    upload_id: str | None = None  # (#12)
    raw_text: str
    share_prices_publicly: bool
    created_at: datetime
    items: list[ReceiptItemRead] = []


class NormalizationSuggestionRead(BaseModel):
    product_id: int
    product_name: str
    score: float
    matched_on: str
    auto_match: bool


class StoreLookup(BaseModel):
    """Where the store is, as found on upload and confirmed by the user on save (#5).

    `source` is "address" (printed address geocoded), "name" (no printed address; looked
    up by store name, e.g. "Save-On-Foods UBC, Vancouver, BC") or "none" (neither worked:
    the store is saved with its chain name only).
    """

    address: str | None = None
    latitude: float | None = None
    longitude: float | None = None
    source: LocationSource = "none"


class ParsedReceiptItemRead(BaseModel):
    line: str
    name: str
    quantity: str | None
    unit: str | None = None
    unit_price: float | None = None
    unit_price_unit: str | None = None
    # Price actually paid for the line.
    price: float
    # (#4) price before card / multi-buy discounts, and the deal text as printed.
    regular_price: float | None = None
    deal: str | None = None
    # (#4) grouping. `group` is the user's alias group when one exists for this line,
    # otherwise Gemini's group. `group_id` is set when it is an existing catalog group.
    group: str | None = None
    group_id: int | None = None
    brand: str | None = None
    attributes: Attributes = {}
    confidence: float | None = None
    # (#4) flagged when confidence is low, the group doesn't closely match an existing
    # group, or it conflicts with one of the user's aliases. `review_reasons` says which:
    # "low_confidence" | "new_group" | "alias_conflict".
    needs_review: bool = False
    review_reasons: list[str] = []
    normalization_suggestion: NormalizationSuggestionRead | None = None


class ParsedReceiptRead(BaseModel):
    store_name: str
    store_chain: str | None = None  # (#5) e.g. "No Frills" for "SIMON'S NF VANCOUVER ALMA"
    store_branch: str | None = None  # (#5)
    store_location_text: str | None
    store_lookup: StoreLookup | None = None  # (#5) shown on the upload page to confirm
    purchased_at: date | None
    # (#4) date in the future or older than ~18 months: ask the user to confirm it.
    purchased_at_needs_review: bool = False
    # (#4) printed subtotal, and whether items + excluded lines fail to add up to it.
    subtotal: float | None = None
    subtotal_mismatch: bool = False
    items: list[ParsedReceiptItemRead]


class ReceiptPreviewResponse(BaseModel):
    upload_id: str | None = None  # (#12) server-issued; save references it
    image_path: str | None = None  # deprecated; removed by #12
    original_filename: str | None
    extracted_text: str
    parsed: ParsedReceiptRead


class CorrectedReceiptItem(BaseModel):
    name: str
    price: float
    quantity: str | None = None
    unit: str | None = None
    unit_price: float | None = None
    unit_price_unit: str | None = None
    source_line: str | None = None
    # Grouping. With `group_id` or `group`, the item is saved as the user's variant
    # (group, brand, attributes), created if new, and the line is recorded as the user's
    # alias. Without either, the user's alias for the line decides; failing that, the
    # legacy name matching (normalized_product_id / suggestion) applies.
    group_id: int | None = None
    group: str | None = None
    brand: str | None = None
    attributes: Attributes | None = None
    regular_price: float | None = None
    deal: str | None = None
    normalized_product_id: int | None = None
    reject_normalization_suggestion: bool = False


class SaveReceiptRequest(BaseModel):
    store_name: str
    store_chain: str | None = None  # (#5) defaults to the store name (chain of one)
    store_branch: str | None = None  # (#5)
    store_location_text: str | None = None
    store_lookup: StoreLookup | None = None  # (#5) the lookup the user confirmed
    purchased_at: date | None = None
    upload_id: str | None = None  # (#12) from the upload response; must be the user's
    image_path: str | None = None  # deprecated; #12 rejects client-supplied paths
    original_filename: str | None = None
    raw_text: str = ""
    share_prices_publicly: bool = False
    items: list[CorrectedReceiptItem]


# ---------------------------------------------------------------- product-first search (#7)


class ProductCandidate(BaseModel):
    """Step 1 result: one product variant the user can pick."""

    product_id: int
    name: str
    group_id: int
    group_name: str
    brand: str | None = None
    attributes: Attributes = {}
    # False for another user's publicly shared product (community only).
    is_own: bool = True
    observations: int = 0
    last_purchased_at: date | None = None


class ProductSearchResponse(BaseModel):
    """GET /search/products?q= (#7). Matches product name, group name and the user's
    aliases, normalising case, punctuation and simple plurals."""

    query: str
    products: list[ProductCandidate]


class PriceObservation(BaseModel):
    """One receipt line behind a store's price."""

    item_id: int
    receipt_id: int
    raw_item_name: str
    price: float  # paid, line total
    regular_price: float | None = None  # line total before discounts (#8)
    deal: str | None = None  # (#8)
    quantity: float | None = None
    unit: str | None = None
    purchased_at: date | None = None


class ShelfDifference(BaseModel):
    """Store price minus the shelf price (#9). Negative = the store is cheaper."""

    per_basis: float  # in the result's unit basis (e.g. $/kg)
    per_shelf_unit: float  # in the shelf tag's unit (e.g. $/lb)
    cheaper_than_shelf: bool


class StorePrice(BaseModel):
    """One store's price for one product variant.

    `headline_unit_price` is the most recent observation's unit price on `unit_basis`,
    from the paid or regular price depending on the request's `price_basis`.
    `lowest_unit_price` is the lowest ever on the same basis. Both are None in the
    can't-compare section (total-only prices).
    """

    store_id: int
    store_name: str
    chain: str | None = None
    branch: str | None = None
    address: str | None = None
    distance_km: float | None = None  # (#11) when a location was supplied and known
    product_id: int
    product_name: str
    group_name: str
    brand: str | None = None
    attributes: Attributes = {}
    # How this variant differs from the searched one, e.g. ["organic"] or ["conventional"].
    tags: list[str] = []
    unit_basis: UnitBasis | None = None
    headline_unit_price: float | None = None
    paid_unit_price: float | None = None
    regular_unit_price: float | None = None
    lowest_unit_price: float | None = None
    lowest_purchased_at: date | None = None
    most_recent: PriceObservation
    item_ids: list[int] = []  # every observation; most recent first
    observations: int
    shelf_difference: ShelfDifference | None = None  # (#9)


class ShelfPrice(BaseModel):
    """The shelf price the user typed, echoed back converted to the results' basis (#9)."""

    price: float
    unit: str
    text: str | None = None
    unit_basis: UnitBasis | None = None
    normalized_price: float | None = None  # per kg / per L / per item
    is_cheapest: bool = False  # no ranked store is cheaper than the shelf


class ProductPriceComparison(BaseModel):
    """GET /search/products/{product_id}/prices (#7; #8 price_basis; #9 shelf; #11 radius).

    Sections:
    - exact: the searched variant, ranked;
    - same_group: other variants in the group, ranked, tagged by how they differ;
    - cant_compare: total-only prices (no quantity/unit), exact or same-group, never ranked;
    - distance_unknown: stores without coordinates, only when a location was supplied (#11);
    - community: other users' publicly shared prices in the same group, filtered by the
      same radius; empty without a location.
    Ranked sections are ordered by unit basis, then ascending headline price; never by
    distance.
    """

    product: ProductCandidate
    price_basis: PriceBasis = "paid"
    location_applied: bool = False
    radius_km: float | None = None
    exact: list[StorePrice] = []
    same_group: list[StorePrice] = []
    cant_compare: list[StorePrice] = []
    distance_unknown: list[StorePrice] = []
    community: list[StorePrice] = []
    shelf: ShelfPrice | None = None


# ---------------------------------------------------------------- re-grouping (#10)


class MoveItemRequest(BaseModel):
    """POST /items/{item_id}/group: exactly one of `group_id` or `new_group_name`."""

    group_id: int | None = None
    new_group_name: str | None = Field(default=None, max_length=255)


class MoveItemResponse(BaseModel):
    item_id: int
    product_id: int
    group_id: int
    group_name: str
    alias: str  # the user's alias now pointing at the item's product


# ---------------------------------------------------------------- legacy search (retired by #7)


class SearchResult(BaseModel):
    item_id: int
    raw_item_name: str
    name: str
    normalized_product_name: str | None
    quantity: float | None
    unit: str | None
    source_unit_price: float | None = None
    source_unit_price_unit: str | None = None
    price: float
    unit_price: float | None = None
    unit_price_label: str | None = None
    comparison_price: float | None = None
    comparison_basis: str = "total"
    comparison_reliable: bool = False
    comparison_warning: str | None = None
    store_id: int
    store_name: str
    purchased_at: date | None
    receipt_id: int


class ProductSearchCandidate(BaseModel):
    product_id: int
    name: str
    category: str | None
    aliases: list[str]
    matched_raw_item_names: list[str]
    lowest_observed_price: float | None
    most_recent_observed_price: float | None
    last_purchased_at: date | None


class ProductPurchaseRecord(BaseModel):
    item_id: int
    receipt_id: int
    raw_item_name: str
    price: float
    unit_price: float | None = None
    unit_price_unit: str | None = None
    quantity: float | None
    unit: str | None
    purchased_at: date | None


class ProductStorePriceGroup(BaseModel):
    store_id: int
    store_name: str
    lowest_observed_price: float
    most_recent_observed_price: float
    last_purchased_at: date | None
    purchases: list[ProductPurchaseRecord]


class ProductPriceHistory(BaseModel):
    product_id: int
    product_name: str
    stores: list[ProductStorePriceGroup]


class StorePriceSummary(BaseModel):
    store_name: str
    lowest_price: float
    highest_price: float
    average_price: float
    observations: int
    lowest_unit_price: float | None = None
    lowest_unit_price_label: str | None = None
    comparison_price: float
    comparison_basis: str
    comparison_reliable: bool
    comparison_warning: str | None = None


class CommunityPriceSummary(BaseModel):
    product_name: str
    store_name: str
    price: float
    unit_price: float | None = None
    unit_price_label: str | None = None
    comparison_price: float
    comparison_basis: str
    comparison_reliable: bool
    comparison_warning: str | None = None
    seen_at: date | None
    observations: int
    distance_km: float
    maps_url: str


class CompareResult(BaseModel):
    query: str
    matches: list[SearchResult]
    by_store: list[StorePriceSummary]
    community_prices: list[CommunityPriceSummary] = []
