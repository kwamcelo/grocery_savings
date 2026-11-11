// #7 Product-first search page. Locked acceptance tests.
//
// Page contract (queried by role and text only):
// - a search box: role "searchbox" named /search/i; Enter submits;
// - a product picker: one button per product, named with the product's name;
//   skipped when only one product matches;
// - results as sections (role "region", named by their heading) - the searched variant
//   /prices for/i, other variants /other variants/i, can't compare /can.?t compare/i,
//   community /community/i - each holding one card (role "article", named with the store)
//   per store; no table.
// Expected-failure ids: tests/expected-failures.txt (see the root CLAUDE.md).

import { existsSync } from "node:fs";
import path from "node:path";
import { render, screen, waitFor, within } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { beforeEach, describe, expect, vi } from "vitest";
import * as api from "@/lib/api";
import SearchPage from "@/app/search/page";
import { acceptanceTests } from "./acceptance";
import { comparison, daysAgo, denyGeolocation, product, storePrice } from "./fixtures";

vi.mock("@/lib/api", async (importOriginal) => ({
  ...(await importOriginal<object>()),
  ...(await import("./fixtures")).apiMocks(),
}));
vi.mock("@/components/AuthProvider", async () => (await import("./fixtures")).authProviderMock);
vi.mock("next/navigation", async () => (await import("./fixtures")).nextNavigationMock);

const ticketTest = acceptanceTests(import.meta.url);
const mocked = vi.mocked(api);

const GINGER = product({ product_id: 1, name: "Ginger" });
const ORGANIC_GINGER = product({ product_id: 2, name: "Organic Ginger", attributes: { organic: true } });

async function search(query: string) {
  const user = userEvent.setup();
  render(<SearchPage />);
  await user.type(await screen.findByRole("searchbox", { name: /search/i }), `${query}{enter}`);
  return user;
}

function region(name: RegExp) {
  return screen.getByRole("region", { name });
}

beforeEach(() => {
  denyGeolocation();
});

describe("[#7] Search page", () => {
  ticketTest(7, "has a large search box and shows results as cards, not a table", async () => {
    mocked.findProducts.mockResolvedValue({ query: "ginger", products: [GINGER] });
    mocked.compareProductPrices.mockResolvedValue(comparison());

    await search("ginger");

    expect(await screen.findByRole("article", { name: /no frills/i })).toBeInTheDocument();
    expect(screen.queryByRole("table")).not.toBeInTheDocument();
  });

  ticketTest(7, "lists matching products to pick the exact variant", async () => {
    mocked.findProducts.mockResolvedValue({ query: "ginger", products: [GINGER, ORGANIC_GINGER] });
    mocked.compareProductPrices.mockResolvedValue(comparison({ product: ORGANIC_GINGER }));

    const user = await search("ginger");

    expect(mocked.findProducts).toHaveBeenCalledWith("ginger");
    expect(await screen.findByRole("button", { name: /^ginger/i })).toBeInTheDocument();
    expect(mocked.compareProductPrices).not.toHaveBeenCalled();
    await user.click(screen.getByRole("button", { name: /organic ginger/i }));
    await waitFor(() => expect(mocked.compareProductPrices).toHaveBeenCalled());
    expect(mocked.compareProductPrices.mock.calls[0][0]).toBe(2);
  });

  ticketTest(7, "skips the product step when only one product matches", async () => {
    mocked.findProducts.mockResolvedValue({ query: "ginger", products: [GINGER] });
    mocked.compareProductPrices.mockResolvedValue(comparison());

    await search("ginger");

    await waitFor(() => expect(mocked.compareProductPrices).toHaveBeenCalled());
    expect(mocked.compareProductPrices.mock.calls[0][0]).toBe(1);
    expect(await screen.findByRole("article", { name: /no frills/i })).toBeInTheDocument();
  });

  ticketTest(7, "each card shows the most recent price, the lowest ever and how old the price is", async () => {
    mocked.findProducts.mockResolvedValue({ query: "ginger", products: [GINGER] });
    mocked.compareProductPrices.mockResolvedValue(
      comparison({
        exact: [
          storePrice({
            headline_unit_price: 5.2,
            paid_unit_price: 5.2,
            regular_unit_price: 5.2,
            lowest_unit_price: 4.37,
            lowest_purchased_at: daysAgo(60),
            observations: 2,
            most_recent: {
              item_id: 7,
              receipt_id: 2,
              raw_item_name: "GINGER ROOT",
              price: 0.52,
              regular_price: 0.52,
              deal: null,
              quantity: 0.1,
              unit: "kg",
              purchased_at: daysAgo(14),
            },
          }),
        ],
      }),
    );

    await search("ginger");

    const card = await screen.findByRole("article", { name: /no frills/i });
    expect(within(card).getByText(/\$5\.20\s*\/\s*kg/i)).toBeInTheDocument();
    expect(within(card).getByText(/lowest.*\$4\.37/i)).toBeInTheDocument();
    expect(within(card).getByText(/2 weeks ago/i)).toBeInTheDocument();
  });

  ticketTest(7, "lists other variants in the group below, tagged by how they differ", async () => {
    mocked.findProducts.mockResolvedValue({ query: "ginger", products: [GINGER] });
    mocked.compareProductPrices.mockResolvedValue(
      comparison({
        same_group: [
          storePrice({
            store_id: 3,
            store_name: "Save-On-Foods UBC",
            chain: "Save-On-Foods",
            branch: "UBC",
            product_id: 2,
            product_name: "Organic Ginger",
            attributes: { organic: true },
            tags: ["organic"],
            headline_unit_price: 9.9,
          }),
        ],
      }),
    );

    await search("ginger");

    await screen.findByRole("article", { name: /no frills/i });
    const variants = region(/other variants/i);
    const card = within(variants).getByRole("article", { name: /save-on-foods/i });
    expect(within(card).getByText(/organic/i)).toBeInTheDocument();
    expect(within(card).getByText(/\$9\.90\s*\/\s*kg/i)).toBeInTheDocument();
    expect(within(region(/prices for/i)).queryByRole("article", { name: /save-on-foods/i })).not.toBeInTheDocument();
  });

  ticketTest(7, "puts total-only prices in a separate can't compare section", async () => {
    mocked.findProducts.mockResolvedValue({ query: "ground beef", products: [product({ name: "Lean Ground Beef" })] });
    mocked.compareProductPrices.mockResolvedValue(
      comparison({
        product: product({ name: "Lean Ground Beef" }),
        exact: [
          storePrice({ store_id: 3, store_name: "Save-On-Foods UBC", chain: "Save-On-Foods", unit_basis: "item", headline_unit_price: 9.5 }),
        ],
        cant_compare: [
          storePrice({
            unit_basis: null,
            headline_unit_price: null,
            paid_unit_price: null,
            regular_unit_price: null,
            lowest_unit_price: null,
            most_recent: {
              item_id: 9,
              receipt_id: 3,
              raw_item_name: "LEAN GROUND BEEF",
              price: 22.72,
              regular_price: 22.72,
              deal: null,
              quantity: null,
              unit: null,
              purchased_at: daysAgo(5),
            },
          }),
        ],
      }),
    );

    await search("ground beef");

    await screen.findByRole("article", { name: /save-on-foods/i });
    const cantCompare = region(/can.?t compare/i);
    const card = within(cantCompare).getByRole("article", { name: /no frills/i });
    expect(within(card).getByText(/\$22\.72/)).toBeInTheDocument();
    expect(within(region(/prices for/i)).queryByRole("article", { name: /no frills/i })).not.toBeInTheDocument();
  });

  ticketTest(7, "keeps community prices in their own section", async () => {
    mocked.findProducts.mockResolvedValue({ query: "ginger", products: [GINGER] });
    mocked.compareProductPrices.mockResolvedValue(
      comparison({
        location_applied: true,
        radius_km: 10,
        community: [storePrice({ store_id: 9, store_name: "Kim's Mart", chain: "Kim's Mart", distance_km: 0.4, headline_unit_price: 4.39 })],
      }),
    );

    await search("ginger");

    await screen.findByRole("article", { name: /no frills/i });
    expect(within(region(/community/i)).getByRole("article", { name: /kim's mart/i })).toBeInTheDocument();
    expect(within(region(/prices for/i)).queryByRole("article", { name: /kim's mart/i })).not.toBeInTheDocument();
  });

  ticketTest(7, "the old compare page is gone", () => {
    expect(existsSync(path.join(process.cwd(), "app", "compare"))).toBe(false);
  });
});
