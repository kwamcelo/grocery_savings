// #8 Deal display + paid/regular toggle on the search page. Locked acceptance tests.
//
// Page contract: a card with a deal shows the deal text, the regular price and
// "Paid $x"; a card without a deal shows none of that. A "Compare by" choice is two
// radios named /paid/i and /regular/i (paid selected by default) and re-queries
// compareProductPrices with priceBasis.
// Expected-failure ids: tests/expected-failures.txt (see the root CLAUDE.md).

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

const AVOCADO = product({ product_id: 4, name: "Avocados", group_name: "Avocado" });

const SAVE_ON_DEAL = storePrice({
  store_id: 3,
  store_name: "Save-On-Foods UBC",
  chain: "Save-On-Foods",
  branch: "UBC",
  product_id: 4,
  product_name: "Avocados",
  group_name: "Avocado",
  unit_basis: "item",
  headline_unit_price: 2.0,
  paid_unit_price: 2.0,
  regular_unit_price: 2.99,
  lowest_unit_price: 2.0,
  most_recent: {
    item_id: 31,
    receipt_id: 3,
    raw_item_name: "AVOCADOS",
    price: 6.0,
    regular_price: 8.97,
    deal: "Card 3 for $6.00",
    quantity: 3,
    unit: "ct",
    purchased_at: daysAgo(3),
  },
});

const CITY_NO_DEAL = storePrice({
  store_id: 5,
  store_name: "City Avenue Market - Commercial Dr",
  chain: "City Avenue Market",
  branch: "Commercial Dr",
  product_id: 4,
  product_name: "Avocados",
  group_name: "Avocado",
  unit_basis: "item",
  headline_unit_price: 2.49,
  paid_unit_price: 2.49,
  regular_unit_price: 2.49,
  lowest_unit_price: 2.49,
  most_recent: {
    item_id: 32,
    receipt_id: 4,
    raw_item_name: "Avocado",
    price: 2.49,
    regular_price: 2.49,
    deal: null,
    quantity: 1,
    unit: "ct",
    purchased_at: daysAgo(3),
  },
});

async function showAvocados() {
  const user = userEvent.setup();
  mocked.findProducts.mockResolvedValue({ query: "avocado", products: [AVOCADO] });
  mocked.compareProductPrices.mockResolvedValue(
    comparison({ product: AVOCADO, exact: [SAVE_ON_DEAL, CITY_NO_DEAL] }),
  );
  render(<SearchPage />);
  await user.type(await screen.findByRole("searchbox", { name: /search/i }), "avocado{enter}");
  await screen.findByRole("article", { name: /save-on-foods/i });
  return user;
}

beforeEach(() => {
  denyGeolocation();
});

describe("[#8] Deals on the search page", () => {
  ticketTest(8, "a deal card shows the deal, the regular price and what was paid", async () => {
    await showAvocados();

    const card = screen.getByRole("article", { name: /save-on-foods/i });
    expect(within(card).getByText(/card 3 for \$6\.00/i)).toBeInTheDocument();
    expect(within(card).getByText(/regular.*\$8\.97/i)).toBeInTheDocument();
    expect(within(card).getByText(/paid.*\$6\.00/i)).toBeInTheDocument();
  });

  ticketTest(8, "a card without a deal shows no deal line", async () => {
    await showAvocados();

    const card = screen.getByRole("article", { name: /city avenue/i });
    expect(within(card).queryByText(/regular/i)).not.toBeInTheDocument();
    expect(within(card).queryByText(/ for \$/i)).not.toBeInTheDocument();
  });

  ticketTest(8, "the paid / regular toggle re-ranks by the chosen price", async () => {
    const user = await showAvocados();

    const paid = screen.getByRole("radio", { name: /paid/i });
    const regular = screen.getByRole("radio", { name: /regular/i });
    expect(paid).toBeChecked();
    expect(mocked.compareProductPrices.mock.calls[0][1]?.priceBasis ?? "paid").toBe("paid");

    await user.click(regular);

    await waitFor(() =>
      expect(mocked.compareProductPrices).toHaveBeenLastCalledWith(4, expect.objectContaining({ priceBasis: "regular" })),
    );
    expect(regular).toBeChecked();
  });
});
