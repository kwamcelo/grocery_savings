// Locked fixtures for the page acceptance tests: a signed-in user, a mocked lib/api.ts,
// geolocation stubs and builders for API responses (shapes from lib/api.ts).
//
// Each test file mocks modules itself (vi.mock is hoisted per file):
//
//   vi.mock("@/lib/api", async (importOriginal) => ({
//     ...(await importOriginal<object>()), ...(await import("./fixtures")).apiMocks(),
//   }));
//   vi.mock("@/components/AuthProvider", async () => (await import("./fixtures")).authProviderMock);
//   vi.mock("next/navigation", async () => (await import("./fixtures")).nextNavigationMock);

import type { ReactNode } from "react";
import { vi } from "vitest";
import type {
  ParsedReceiptItem,
  ProductCandidate,
  ProductPriceComparison,
  Receipt,
  ReceiptPreviewResponse,
  StorePrice,
} from "@/lib/api";

// ---------------------------------------------------------------- module mocks

export const API_FUNCTIONS = [
  // product-first search
  "findProducts",
  "compareProductPrices",
  "listGroups",
  "moveItemToGroup",
  "geocodePostalCode",
  // receipts
  "previewReceipt",
  "saveReceipt",
  "fetchReceipts",
  // legacy search (retired by #7)
  "searchItems",
  "searchProducts",
  "fetchProductPriceHistory",
  "compareItems",
] as const;

/** vi.fn() for every backend call. Unconfigured calls reject, so nothing hits the network. */
export function apiMocks(): Record<(typeof API_FUNCTIONS)[number], ReturnType<typeof vi.fn>> {
  return Object.fromEntries(
    API_FUNCTIONS.map((name) => [
      name,
      vi.fn(async () => {
        throw new Error(`${name} is not mocked in this test`);
      }),
    ]),
  ) as Record<(typeof API_FUNCTIONS)[number], ReturnType<typeof vi.fn>>;
}

export const signedIn = {
  isConfigured: true,
  isLoading: false,
  session: { access_token: "test-token" },
  user: { id: "test-user", email: "test@example.com" },
  accessToken: "test-token",
  signOut: async () => {},
};

export const authProviderMock = {
  useAuth: () => signedIn,
  AuthProvider: ({ children }: { children: ReactNode }) => children,
};

export const nextNavigationMock = {
  useRouter: () => ({ push: vi.fn(), replace: vi.fn(), refresh: vi.fn(), back: vi.fn(), prefetch: vi.fn() }),
  usePathname: () => "/",
  useSearchParams: () => new URLSearchParams(),
  redirect: vi.fn(),
  notFound: vi.fn(),
};

// ---------------------------------------------------------------- geolocation

type GeolocationStub = { getCurrentPosition: ReturnType<typeof vi.fn>; watchPosition: ReturnType<typeof vi.fn>; clearWatch: ReturnType<typeof vi.fn> };

function stubGeolocation(getCurrentPosition: (...args: never[]) => void): GeolocationStub {
  const geolocation = {
    getCurrentPosition: vi.fn(getCurrentPosition),
    watchPosition: vi.fn(() => 1),
    clearWatch: vi.fn(),
  };
  Object.defineProperty(window.navigator, "geolocation", { value: geolocation, configurable: true });
  return geolocation;
}

/** The browser grants location access with these coordinates. */
export function grantGeolocation(latitude: number, longitude: number): GeolocationStub {
  return stubGeolocation(((success: PositionCallback) =>
    success({
      coords: { latitude, longitude, accuracy: 10 },
      timestamp: Date.now(),
    } as unknown as GeolocationPosition)) as never);
}

/** The shopper declines location access. */
export function denyGeolocation(): GeolocationStub {
  return stubGeolocation(((_success: PositionCallback, error?: PositionErrorCallback) =>
    error?.({ code: 1, message: "User denied Geolocation", PERMISSION_DENIED: 1 } as GeolocationPositionError)) as never);
}

// ---------------------------------------------------------------- builders

/** "YYYY-MM-DD", `days` before today (local time). */
export function daysAgo(days: number): string {
  const date = new Date();
  date.setDate(date.getDate() - days);
  const pad = (value: number) => String(value).padStart(2, "0");
  return `${date.getFullYear()}-${pad(date.getMonth() + 1)}-${pad(date.getDate())}`;
}

export function product(overrides: Partial<ProductCandidate> = {}): ProductCandidate {
  return {
    product_id: 1,
    name: "Ginger",
    group_id: 10,
    group_name: "Ginger",
    brand: null,
    attributes: {},
    is_own: true,
    observations: 2,
    last_purchased_at: daysAgo(14),
    ...overrides,
  };
}

let nextItemId = 100;

export function storePrice(overrides: Partial<StorePrice> = {}): StorePrice {
  const itemId = overrides.most_recent?.item_id ?? nextItemId++;
  return {
    store_id: 1,
    store_name: "No Frills Vancouver Alma",
    chain: "No Frills",
    branch: "Vancouver Alma",
    address: "130-2083 Alma St, Vancouver, BC V6R 4N6",
    distance_km: null,
    product_id: 1,
    product_name: "Ginger",
    group_name: "Ginger",
    brand: null,
    attributes: {},
    tags: [],
    unit_basis: "kg",
    headline_unit_price: 4.37,
    paid_unit_price: 4.37,
    regular_unit_price: 4.37,
    lowest_unit_price: 4.37,
    lowest_purchased_at: daysAgo(14),
    most_recent: {
      item_id: itemId,
      receipt_id: 1,
      raw_item_name: "GINGER ROOT",
      price: 0.35,
      regular_price: 0.35,
      deal: null,
      quantity: 0.08,
      unit: "kg",
      purchased_at: daysAgo(14),
    },
    item_ids: [itemId],
    observations: 1,
    shelf_difference: null,
    ...overrides,
  };
}

export function comparison(overrides: Partial<ProductPriceComparison> = {}): ProductPriceComparison {
  return {
    product: product(),
    price_basis: "paid",
    location_applied: false,
    radius_km: null,
    exact: [storePrice()],
    same_group: [],
    cant_compare: [],
    distance_unknown: [],
    community: [],
    shelf: null,
    ...overrides,
  };
}

export function parsedItem(overrides: Partial<ParsedReceiptItem> = {}): ParsedReceiptItem {
  return {
    line: "Yellow Potato 1.64 lb @ $1.99 / lb",
    name: "Yellow Potato",
    quantity: "1.64",
    unit: "lb",
    unit_price: 1.99,
    unit_price_unit: "lb",
    price: 3.26,
    regular_price: 3.26,
    deal: null,
    group: "Potato",
    group_id: 3,
    brand: null,
    attributes: { variety: "yellow" },
    confidence: 0.97,
    needs_review: false,
    review_reasons: [],
    normalization_suggestion: null,
    ...overrides,
  };
}

export const MEAT_LINE = parsedItem({
  line: "MEAT 9.74",
  name: "MEAT",
  quantity: null,
  unit: null,
  unit_price: null,
  unit_price_unit: null,
  price: 9.74,
  regular_price: 9.74,
  group: "Meat",
  group_id: 4,
  attributes: {},
  confidence: 0.3,
  needs_review: true,
  review_reasons: ["low_confidence"],
});

export const SODA_DEAL_LINE = parsedItem({
  line: "KOBE Melon Cream Soda 350ml 2 @ $1.99 Multiple Item 2 @ $2.99",
  name: "KOBE Melon Cream Soda 350ml",
  quantity: "2",
  unit: "ct",
  unit_price: 1.99,
  unit_price_unit: "ct",
  price: 2.99,
  regular_price: 3.98,
  deal: "2 for $2.99",
  group: "Cream Soda",
  group_id: 5,
  brand: "Kobe",
  attributes: { flavor: "melon", size: 350, size_unit: "ml" },
  confidence: 0.95,
});

export function preview(overrides: Partial<ReceiptPreviewResponse> = {}): ReceiptPreviewResponse {
  return {
    upload_id: "upl_test_123",
    image_path: null,
    original_filename: "IMG_4254.HEIC",
    extracted_text: "Kim's MART",
    parsed: {
      store_name: "Kim's MART",
      store_chain: "Kim's Mart",
      store_branch: null,
      store_location_text: "519, 523 E.Broadway Vancouver, BC V5T 1X4",
      store_lookup: {
        address: "523 E Broadway, Vancouver, BC V5T 1X4",
        latitude: 49.2626876,
        longitude: -123.0924045,
        source: "address",
      },
      purchased_at: "2026-06-03",
      purchased_at_needs_review: false,
      subtotal: 21.99,
      subtotal_mismatch: false,
      items: [MEAT_LINE, parsedItem(), SODA_DEAL_LINE],
    },
    ...overrides,
  };
}

export function savedReceipt(overrides: Partial<Receipt> = {}): Receipt {
  return {
    id: 1,
    user_id: "test-user",
    store_id: 1,
    store_name: "Kim's MART",
    store_chain: "Kim's Mart",
    purchased_at: "2026-06-03",
    original_filename: "IMG_4254.HEIC",
    image_path: null,
    upload_id: "upl_test_123",
    raw_text: "",
    share_prices_publicly: false,
    created_at: "2026-06-03T12:00:00",
    items: [],
    ...overrides,
  };
}
