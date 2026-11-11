// #9 Shelf-price comparison on the search page. Locked acceptance tests.
//
// Page contract: a structured shelf-price input - "Shelf price" (number), "Shelf price
// unit" (select; option values include "lb", "kg", "each") and an optional "Shelf tag text"
// - and a button named /compare/i that re-queries compareProductPrices with
// shelf { price, unit, text }. Each card states its difference in the shelf unit, e.g.
// "$0.50/lb cheaper at T&T"; when nothing is cheaper the page says the shelf price is
// "already the cheapest".
// Expected-failure ids: tests/expected-failures.txt (see the root CLAUDE.md).

import { render, screen, waitFor, within } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { beforeEach, describe, expect, vi } from "vitest";
import * as api from "@/lib/api";
import SearchPage from "@/app/search/page";
import { acceptanceTests } from "./acceptance";
import { comparison, denyGeolocation, product, storePrice } from "./fixtures";

vi.mock("@/lib/api", async (importOriginal) => ({
  ...(await importOriginal<object>()),
  ...(await import("./fixtures")).apiMocks(),
}));
vi.mock("@/components/AuthProvider", async () => (await import("./fixtures")).authProviderMock);
vi.mock("next/navigation", async () => (await import("./fixtures")).nextNavigationMock);

const ticketTest = acceptanceTests(import.meta.url);
const mocked = vi.mocked(api);
const LB = 0.453592;

const GINGER = product({ product_id: 1, name: "Ginger" });
const T_AND_T = storePrice({
  store_id: 8,
  store_name: "T&T Supermarket",
  chain: "T&T Supermarket",
  // $11.00/kg; the shelf is $5.49/lb = $12.10/kg, so T&T is $1.10/kg = $0.50/lb cheaper.
  headline_unit_price: 11.0,
  shelf_difference: { per_basis: -1.1, per_shelf_unit: -1.1 * LB, cheaper_than_shelf: true },
});

async function showGinger() {
  const user = userEvent.setup();
  mocked.findProducts.mockResolvedValue({ query: "ginger", products: [GINGER] });
  mocked.compareProductPrices.mockResolvedValue(comparison());
  render(<SearchPage />);
  await user.type(await screen.findByRole("searchbox", { name: /search/i }), "ginger{enter}");
  await screen.findByRole("article", { name: /no frills/i });
  return user;
}

async function enterShelfPrice(user: ReturnType<typeof userEvent.setup>, price: string, unit: string) {
  await user.type(screen.getByLabelText(/^shelf price$/i), price);
  await user.selectOptions(screen.getByLabelText(/shelf price unit/i), unit);
  await user.click(screen.getByRole("button", { name: /compare/i }));
}

beforeEach(() => {
  denyGeolocation();
});

describe("[#9] Shelf price", () => {
  ticketTest(9, "sends the shelf price and unit with the comparison", async () => {
    const user = await showGinger();
    mocked.compareProductPrices.mockResolvedValue(
      comparison({ shelf: { price: 5.49, unit: "lb", text: null, unit_basis: "kg", normalized_price: 12.1, is_cheapest: false } }),
    );

    await enterShelfPrice(user, "5.49", "lb");

    await waitFor(() =>
      expect(mocked.compareProductPrices).toHaveBeenLastCalledWith(
        1,
        expect.objectContaining({ shelf: expect.objectContaining({ price: 5.49, unit: "lb" }) }),
      ),
    );
  });

  ticketTest(9, "each store says how much cheaper it is in the shelf unit", async () => {
    const user = await showGinger();
    mocked.compareProductPrices.mockResolvedValue(
      comparison({
        exact: [T_AND_T],
        shelf: { price: 5.49, unit: "lb", text: null, unit_basis: "kg", normalized_price: 12.1, is_cheapest: false },
      }),
    );

    await enterShelfPrice(user, "5.49", "lb");

    const card = await screen.findByRole("article", { name: /t&t/i });
    expect(within(card).getByText(/\$0\.50\s*\/\s*lb cheaper at T&T/i)).toBeInTheDocument();
    expect(screen.queryByText(/already the cheapest/i)).not.toBeInTheDocument();
  });

  ticketTest(9, "says when the shelf price is already the cheapest", async () => {
    const user = await showGinger();
    mocked.compareProductPrices.mockResolvedValue(
      comparison({
        exact: [storePrice({ shelf_difference: { per_basis: 1.06, per_shelf_unit: 0.48, cheaper_than_shelf: false } })],
        shelf: { price: 1.5, unit: "lb", text: null, unit_basis: "kg", normalized_price: 3.31, is_cheapest: true },
      }),
    );

    await enterShelfPrice(user, "1.50", "lb");

    expect(await screen.findByText(/already the cheapest/i)).toBeInTheDocument();
  });
});
