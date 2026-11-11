import { supabase } from "@/lib/supabase";

export const API_URL = process.env.NEXT_PUBLIC_API_URL ?? "/api";

// Types mirror backend/app/schemas.py. "(#N)" marks fields/shapes owned by ticket N of
// docs/specs/product-first-price-comparison.md; until it lands they hold their defaults.

/** Variant attributes, e.g. { organic: true, size: 355, size_unit: "ml" }. */
export type Attributes = Record<string, string | number | boolean | null>;

/** The basis comparable prices are normalised to: per kg, per L, or per item. */
export type UnitBasis = "kg" | "l" | "item";

/** Rank unit prices by what was actually paid (default) or by the regular price. */
export type PriceBasis = "paid" | "regular";

/** How a store's location was found. */
export type LocationSource = "address" | "name" | "none";

export type ReceiptItem = {
  id: number;
  receipt_id: number;
  store_id: number;
  normalized_product_id: number | null;
  product_group_id: number | null;
  group_name: string | null;
  brand: string | null;
  attributes: Attributes;
  raw_item_name: string;
  source_line: string | null;
  name: string;
  normalized_product_name: string | null;
  quantity: number | null;
  unit: string | null;
  unit_price: number | null;
  unit_price_unit: string | null;
  price: number;
  regular_price: number | null;
  deal: string | null;
  purchased_at: string | null;
};

export type Receipt = {
  id: number;
  user_id: string | null;
  store_id: number;
  store_name: string;
  store_chain: string | null;
  purchased_at: string | null;
  original_filename: string | null;
  /** Deprecated; replaced by upload_id (#12). */
  image_path: string | null;
  upload_id: string | null;
  raw_text: string;
  share_prices_publicly: boolean;
  created_at: string;
  items: ReceiptItem[];
};

/** Where the store is, as found on upload and confirmed on save (#5). */
export type StoreLookup = {
  address: string | null;
  latitude: number | null;
  longitude: number | null;
  source: LocationSource;
};

export type ParsedReceiptItem = {
  line: string;
  name: string;
  quantity: string | null;
  unit: string | null;
  unit_price: number | null;
  unit_price_unit: string | null;
  /** Price actually paid for the line. */
  price: number;
  /** (#4) Price before card / multi-buy discounts, and the deal text as printed. */
  regular_price: number | null;
  deal: string | null;
  /** (#4) The user's alias group for this line if any, else Gemini's group. */
  group: string | null;
  group_id: number | null;
  brand: string | null;
  attributes: Attributes;
  confidence: number | null;
  /** (#4) Show expanded and highlighted on the upload page. */
  needs_review: boolean;
  /** "low_confidence" | "new_group" | "alias_conflict" */
  review_reasons: string[];
  normalization_suggestion: NormalizationSuggestion | null;
};

export type NormalizationSuggestion = {
  product_id: number;
  product_name: string;
  score: number;
  matched_on: string;
  auto_match: boolean;
};

export type ParsedReceipt = {
  store_name: string;
  /** (#5) e.g. "No Frills" for "SIMON'S NF VANCOUVER ALMA". */
  store_chain: string | null;
  store_branch: string | null;
  store_location_text: string | null;
  /** (#5) Shown on the upload page for the user to confirm. */
  store_lookup: StoreLookup | null;
  purchased_at: string | null;
  /** (#4) In the future or older than ~18 months: ask the user to confirm. */
  purchased_at_needs_review: boolean;
  subtotal: number | null;
  /** (#4) Items + excluded lines don't add up to the printed subtotal. */
  subtotal_mismatch: boolean;
  items: ParsedReceiptItem[];
};

export type ReceiptPreviewResponse = {
  /** (#12) Server-issued; saving references it. */
  upload_id: string | null;
  /** Deprecated; removed by #12. */
  image_path: string | null;
  original_filename: string | null;
  extracted_text: string;
  parsed: ParsedReceipt;
};

export type CorrectedReceiptItem = {
  name: string;
  price: number;
  quantity: string | null;
  unit: string | null;
  unit_price: number | null;
  unit_price_unit: string | null;
  source_line: string | null;
  /** With a group (id or name) the line is saved as the user's variant and alias. */
  group_id?: number | null;
  group?: string | null;
  brand?: string | null;
  attributes?: Attributes | null;
  regular_price?: number | null;
  deal?: string | null;
  normalized_product_id: number | null;
  reject_normalization_suggestion: boolean;
};

export type SaveReceiptRequest = {
  store_name: string;
  store_chain?: string | null;
  store_branch?: string | null;
  store_location_text: string | null;
  /** (#5) The lookup the user confirmed on the upload page. */
  store_lookup?: StoreLookup | null;
  purchased_at: string | null;
  /** (#12) From the upload response. */
  upload_id?: string | null;
  /** Deprecated: #12 rejects client-supplied paths. */
  image_path?: string | null;
  original_filename: string | null;
  raw_text: string;
  share_prices_publicly: boolean;
  items: CorrectedReceiptItem[];
};

export type ProductGroup = {
  id: number;
  name: string;
};

/** Product-first search step 1 (#7): one variant the user can pick. */
export type ProductCandidate = {
  product_id: number;
  name: string;
  group_id: number;
  group_name: string;
  brand: string | null;
  attributes: Attributes;
  /** False for another user's publicly shared product. */
  is_own: boolean;
  observations: number;
  last_purchased_at: string | null;
};

export type ProductSearchResponse = {
  query: string;
  products: ProductCandidate[];
};

export type PriceObservation = {
  item_id: number;
  receipt_id: number;
  raw_item_name: string;
  /** Paid line total. */
  price: number;
  /** (#8) Line total before discounts. */
  regular_price: number | null;
  /** (#8) e.g. "Card 3 for $6.00". */
  deal: string | null;
  quantity: number | null;
  unit: string | null;
  purchased_at: string | null;
};

/** (#9) Store price minus shelf price; negative means the store is cheaper. */
export type ShelfDifference = {
  per_basis: number;
  per_shelf_unit: number;
  cheaper_than_shelf: boolean;
};

/** One store's price for one variant. Unit prices are null in the can't-compare section. */
export type StorePrice = {
  store_id: number;
  store_name: string;
  chain: string | null;
  branch: string | null;
  address: string | null;
  /** (#11) Set when a search location was supplied and the store's location is known. */
  distance_km: number | null;
  product_id: number;
  product_name: string;
  group_name: string;
  brand: string | null;
  attributes: Attributes;
  /** How this variant differs from the searched one, e.g. ["organic"]. */
  tags: string[];
  unit_basis: UnitBasis | null;
  /** Most recent price on unit_basis, paid or regular per the request's price basis. */
  headline_unit_price: number | null;
  paid_unit_price: number | null;
  regular_unit_price: number | null;
  lowest_unit_price: number | null;
  lowest_purchased_at: string | null;
  most_recent: PriceObservation;
  /** Every observation, most recent first. */
  item_ids: number[];
  observations: number;
  shelf_difference: ShelfDifference | null;
};

/** (#9) The shelf price, converted to the results' basis. */
export type ShelfPrice = {
  price: number;
  unit: string;
  text: string | null;
  unit_basis: UnitBasis | null;
  normalized_price: number | null;
  /** No ranked store is cheaper than the shelf. */
  is_cheapest: boolean;
};

/** Product-first search step 2 (#7). Ranked sections are ordered by price, never distance. */
export type ProductPriceComparison = {
  product: ProductCandidate;
  price_basis: PriceBasis;
  location_applied: boolean;
  radius_km: number | null;
  exact: StorePrice[];
  same_group: StorePrice[];
  cant_compare: StorePrice[];
  distance_unknown: StorePrice[];
  community: StorePrice[];
  shelf: ShelfPrice | null;
};

/** (#9) What the shopper typed from the shelf tag; camera scanning can fill it later. */
export type ShelfPriceInput = {
  price: number;
  unit: string;
  text?: string | null;
};

export type ComparePricesOptions = {
  /** (#11) Sent with the request only; never stored. */
  location?: SearchLocation | null;
  radiusKm?: number | null;
  /** (#8) Default "paid". */
  priceBasis?: PriceBasis;
  shelf?: ShelfPriceInput | null;
};

/** (#10) Move to an existing group, or to a new one by name. */
export type MoveTarget = { groupId: number } | { newGroupName: string };

export type MoveItemResult = {
  item_id: number;
  product_id: number;
  group_id: number;
  group_name: string;
  alias: string;
};

export type SearchResult = {
  item_id: number;
  raw_item_name: string;
  name: string;
  normalized_product_name: string | null;
  quantity: number | null;
  unit: string | null;
  source_unit_price: number | null;
  source_unit_price_unit: string | null;
  price: number;
  unit_price: number | null;
  unit_price_label: string | null;
  comparison_price: number | null;
  comparison_basis: string;
  comparison_reliable: boolean;
  comparison_warning: string | null;
  store_id: number;
  store_name: string;
  purchased_at: string | null;
  receipt_id: number;
};

export type StorePriceSummary = {
  store_name: string;
  lowest_price: number;
  highest_price: number;
  average_price: number;
  observations: number;
  lowest_unit_price: number | null;
  lowest_unit_price_label: string | null;
  comparison_price: number;
  comparison_basis: string;
  comparison_reliable: boolean;
  comparison_warning: string | null;
};

export type CommunityPriceSummary = {
  product_name: string;
  store_name: string;
  price: number;
  unit_price: number | null;
  unit_price_label: string | null;
  comparison_price: number;
  comparison_basis: string;
  comparison_reliable: boolean;
  comparison_warning: string | null;
  seen_at: string | null;
  observations: number;
  distance_km: number;
  maps_url: string;
};

export type CompareResult = {
  query: string;
  matches: SearchResult[];
  by_store: StorePriceSummary[];
  community_prices: CommunityPriceSummary[];
};

export type ProductSearchCandidate = {
  product_id: number;
  name: string;
  category: string | null;
  aliases: string[];
  matched_raw_item_names: string[];
  lowest_observed_price: number | null;
  most_recent_observed_price: number | null;
  last_purchased_at: string | null;
};

export type ProductPurchaseRecord = {
  item_id: number;
  receipt_id: number;
  raw_item_name: string;
  price: number;
  unit_price: number | null;
  unit_price_unit: string | null;
  quantity: number | null;
  unit: string | null;
  purchased_at: string | null;
};

export type ProductStorePriceGroup = {
  store_id: number;
  store_name: string;
  lowest_observed_price: number;
  most_recent_observed_price: number;
  last_purchased_at: string | null;
  purchases: ProductPurchaseRecord[];
};

export type ProductPriceHistory = {
  product_id: number;
  product_name: string;
  stores: ProductStorePriceGroup[];
};

export type Account = {
  id: string;
  email: string | null;
  display_name: string | null;
  share_prices_publicly: boolean;
  created_at: string;
};

export type DeleteAccountResult = {
  deleted: boolean;
  auth_account_deleted: boolean;
};

export type SearchLocation = {
  latitude: number;
  longitude: number;
};

export async function fetchAccount(): Promise<Account> {
  const response = await fetch(`${API_URL}/account`, {
    cache: "no-store",
    headers: await authHeaders(),
  });
  if (!response.ok) {
    throw new Error("Unable to load account");
  }
  return response.json();
}

export async function updateAccountSharing(sharePricesPublicly: boolean): Promise<Account> {
  const response = await fetch(`${API_URL}/account/sharing`, {
    method: "PATCH",
    headers: await authHeaders({ "Content-Type": "application/json" }),
    body: JSON.stringify({ share_prices_publicly: sharePricesPublicly }),
  });
  if (!response.ok) {
    throw new Error("Unable to update sharing preference");
  }
  return response.json();
}

export async function deleteAccount(): Promise<DeleteAccountResult> {
  const response = await fetch(`${API_URL}/account`, {
    method: "DELETE",
    headers: await authHeaders(),
  });
  if (!response.ok) {
    throw new Error("Unable to delete account");
  }
  return response.json();
}

export async function previewReceipt(file: File): Promise<ReceiptPreviewResponse> {
  const body = new FormData();
  body.append("file", file);

  const response = await fetch(`${API_URL}/receipts/upload`, {
    method: "POST",
    headers: await authHeaders(),
    body,
  });

  if (!response.ok) {
    throw new Error(await response.text());
  }

  return response.json();
}

export async function saveReceipt(payload: SaveReceiptRequest): Promise<Receipt> {
  const response = await fetch(`${API_URL}/receipts`, {
    method: "POST",
    headers: await authHeaders({ "Content-Type": "application/json" }),
    body: JSON.stringify(payload),
  });

  if (!response.ok) {
    throw new Error(await response.text());
  }

  return response.json();
}

export async function fetchReceipts(): Promise<Receipt[]> {
  const response = await fetch(`${API_URL}/receipts`, {
    cache: "no-store",
    headers: await authHeaders(),
  });
  if (!response.ok) {
    throw new Error("Unable to load receipts");
  }
  return response.json();
}

export async function searchItems(query: string): Promise<SearchResult[]> {
  const response = await fetch(`${API_URL}/items/search?q=${encodeURIComponent(query)}`, {
    headers: await authHeaders(),
  });
  if (!response.ok) {
    throw new Error("Unable to search items");
  }
  return response.json();
}

export async function searchProducts(query: string): Promise<ProductSearchCandidate[]> {
  const response = await fetch(`${API_URL}/products/search?q=${encodeURIComponent(query)}`, {
    headers: await authHeaders(),
  });
  if (!response.ok) {
    throw new Error("Unable to search products");
  }
  return response.json();
}

export async function fetchProductPriceHistory(productId: number): Promise<ProductPriceHistory> {
  const response = await fetch(`${API_URL}/products/${productId}/price-history`, {
    headers: await authHeaders(),
  });
  if (!response.ok) {
    throw new Error("Unable to load product price history");
  }
  return response.json();
}

export async function geocodePostalCode(postalCode: string): Promise<SearchLocation> {
  const response = await fetch(
    `${API_URL}/locations/geocode?postal_code=${encodeURIComponent(postalCode)}`,
    {
      headers: await authHeaders(),
    },
  );
  if (!response.ok) {
    throw new Error("Unable to find that location");
  }
  return response.json();
}

export async function compareItems(
  name: string,
  options: { location?: SearchLocation | null; radiusKm?: number } = {},
): Promise<CompareResult> {
  const params = new URLSearchParams({ name });
  if (options.location && options.radiusKm) {
    params.set("lat", String(options.location.latitude));
    params.set("lng", String(options.location.longitude));
    params.set("radius_km", String(options.radiusKm));
  }

  const response = await fetch(`${API_URL}/items/compare?${params.toString()}`, {
    headers: await authHeaders(),
  });
  if (!response.ok) {
    throw new Error("Unable to compare prices");
  }
  return response.json();
}

/** Product-first search step 1 (#7). */
export async function findProducts(query: string): Promise<ProductSearchResponse> {
  const response = await fetch(`${API_URL}/search/products?q=${encodeURIComponent(query)}`, {
    headers: await authHeaders(),
  });
  if (!response.ok) {
    throw new Error("Unable to search products");
  }
  return response.json();
}

/** Product-first search step 2 (#7; #8 price basis, #9 shelf price, #11 location). */
export async function compareProductPrices(
  productId: number,
  options: ComparePricesOptions = {},
): Promise<ProductPriceComparison> {
  const params = new URLSearchParams();
  if (options.location && options.radiusKm) {
    params.set("lat", String(options.location.latitude));
    params.set("lng", String(options.location.longitude));
    params.set("radius_km", String(options.radiusKm));
  }
  if (options.priceBasis) {
    params.set("price_basis", options.priceBasis);
  }
  if (options.shelf) {
    params.set("shelf_price", String(options.shelf.price));
    params.set("shelf_unit", options.shelf.unit);
    if (options.shelf.text) {
      params.set("shelf_text", options.shelf.text);
    }
  }

  const query = params.toString();
  const response = await fetch(
    `${API_URL}/search/products/${productId}/prices${query ? `?${query}` : ""}`,
    { headers: await authHeaders() },
  );
  if (!response.ok) {
    throw new Error("Unable to compare prices");
  }
  return response.json();
}

/** Shared catalog groups matching the query (#10 move picker). */
export async function listGroups(query: string): Promise<ProductGroup[]> {
  const response = await fetch(`${API_URL}/groups?q=${encodeURIComponent(query)}`, {
    headers: await authHeaders(),
  });
  if (!response.ok) {
    throw new Error("Unable to load groups");
  }
  return response.json();
}

/** Move one of my receipt items to another (or a new) group (#10). */
export async function moveItemToGroup(itemId: number, target: MoveTarget): Promise<MoveItemResult> {
  const body =
    "groupId" in target ? { group_id: target.groupId } : { new_group_name: target.newGroupName };
  const response = await fetch(`${API_URL}/items/${itemId}/group`, {
    method: "POST",
    headers: await authHeaders({ "Content-Type": "application/json" }),
    body: JSON.stringify(body),
  });
  if (!response.ok) {
    throw new Error("Unable to move item");
  }
  return response.json();
}

async function authHeaders(extraHeaders: HeadersInit = {}): Promise<HeadersInit> {
  if (!supabase) {
    throw new Error("Account sign-in is not set up yet.");
  }

  const { data } = await supabase.auth.getSession();
  const token = data.session?.access_token;
  if (!token) {
    throw new Error("Please sign in to continue.");
  }

  return {
    ...extraHeaders,
    Authorization: `Bearer ${token}`,
  };
}

export function formatMoney(value: number): string {
  return new Intl.NumberFormat("en-US", {
    style: "currency",
    currency: "USD",
  }).format(value);
}
