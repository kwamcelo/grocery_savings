// #10 "Move to another group" on search results. Locked acceptance tests.
//
// Page contract: every result card has a button named /move to another group/i. It opens
// a dialog (role "dialog") with a group search textbox named /group/i; matching groups
// (from listGroups) are buttons named with the group; a button named /create/i makes a new
// group from the typed name. Moving calls moveItemToGroup with the card's most recent
// item id, then refreshes the results.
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

const GINGER = product({ product_id: 1, name: "Ginger" });
const GINGER_ALE_AS_GINGER = storePrice({
  store_id: 2,
  store_name: "Kim's Mart",
  chain: "Kim's Mart",
  product_id: 6,
  product_name: "GingerAle, Canada Dry",
  brand: "Canada Dry",
  tags: ["Canada Dry"],
  unit_basis: "l",
  headline_unit_price: 3.63,
  most_recent: {
    item_id: 42,
    receipt_id: 2,
    raw_item_name: "GingerAle, Canada Dry",
    price: 1.29,
    regular_price: 1.29,
    deal: null,
    quantity: 355,
    unit: "ml",
    purchased_at: "2026-05-19",
  },
  item_ids: [42],
});

async function openMoveDialog() {
  const user = userEvent.setup();
  mocked.findProducts.mockResolvedValue({ query: "ginger", products: [GINGER] });
  mocked.compareProductPrices.mockResolvedValue(comparison({ same_group: [GINGER_ALE_AS_GINGER] }));
  mocked.listGroups.mockResolvedValue([{ id: 7, name: "Ginger Ale" }]);
  mocked.moveItemToGroup.mockResolvedValue({ item_id: 42, product_id: 9, group_id: 7, group_name: "Ginger Ale", alias: "gingerale canada dry 355ml 1 29" });
  render(<SearchPage />);
  await user.type(await screen.findByRole("searchbox", { name: /search/i }), "ginger{enter}");
  const card = await screen.findByRole("article", { name: /kim's mart/i });
  await user.click(within(card).getByRole("button", { name: /move to another group/i }));
  return { user, dialog: await screen.findByRole("dialog") };
}

beforeEach(() => {
  denyGeolocation();
});

describe("[#10] Move to another group", () => {
  ticketTest(10, "every result card offers moving it to another group", async () => {
    mocked.findProducts.mockResolvedValue({ query: "ginger", products: [GINGER] });
    mocked.compareProductPrices.mockResolvedValue(comparison({ same_group: [GINGER_ALE_AS_GINGER] }));
    const user = userEvent.setup();
    render(<SearchPage />);
    await user.type(await screen.findByRole("searchbox", { name: /search/i }), "ginger{enter}");

    const cards = await screen.findAllByRole("article");
    expect(cards.length).toBe(2);
    for (const card of cards) {
      expect(within(card).getByRole("button", { name: /move to another group/i })).toBeInTheDocument();
    }
  });

  ticketTest(10, "moves an item to an existing group and refreshes the results", async () => {
    const { user, dialog } = await openMoveDialog();
    const callsBefore = mocked.compareProductPrices.mock.calls.length;

    await user.type(within(dialog).getByRole("textbox", { name: /group/i }), "ginger ale");
    await waitFor(() => expect(mocked.listGroups).toHaveBeenCalled());
    await user.click(await within(dialog).findByRole("button", { name: /^ginger ale$/i }));

    await waitFor(() => expect(mocked.moveItemToGroup).toHaveBeenCalledWith(42, { groupId: 7 }));
    await waitFor(() => expect(mocked.compareProductPrices.mock.calls.length).toBeGreaterThan(callsBefore));
  });

  ticketTest(10, "moves an item to a new group", async () => {
    const { user, dialog } = await openMoveDialog();
    mocked.listGroups.mockResolvedValue([]);

    await user.type(within(dialog).getByRole("textbox", { name: /group/i }), "Soda Pop");
    await user.click(await within(dialog).findByRole("button", { name: /create/i }));

    await waitFor(() => expect(mocked.moveItemToGroup).toHaveBeenCalledWith(42, { newGroupName: "Soda Pop" }));
  });
});
