// #5 Upload page: the looked-up store address for confirmation. Locked acceptance tests.
//
// Page contract: when the preview's store_lookup found an address (by printed address or
// store-name lookup) the page shows that address for the user to confirm, and saving
// sends the store chain and the confirmed lookup.
// Expected-failure ids: tests/expected-failures.txt (see the root CLAUDE.md).

import { render, screen, waitFor } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { describe, expect, vi } from "vitest";
import * as api from "@/lib/api";
import UploadPage from "@/app/upload/page";
import { acceptanceTests } from "./acceptance";
import { parsedItem, preview, savedReceipt } from "./fixtures";

vi.mock("@/lib/api", async (importOriginal) => ({
  ...(await importOriginal<object>()),
  ...(await import("./fixtures")).apiMocks(),
}));
vi.mock("@/components/AuthProvider", async () => (await import("./fixtures")).authProviderMock);
vi.mock("next/navigation", async () => (await import("./fixtures")).nextNavigationMock);

const ticketTest = acceptanceTests(import.meta.url);
const mocked = vi.mocked(api);

const SAVE_ON_UBC_LOOKUP = {
  address: "5945 Berton Ave, Vancouver, BC V6S 0B3",
  latitude: 49.2548182,
  longitude: -123.2365944,
  source: "name" as const,
};

async function readSaveOnReceipt() {
  const user = userEvent.setup();
  const response = preview();
  response.parsed = {
    ...response.parsed,
    store_name: "Save-On-Foods",
    store_chain: "Save-On-Foods",
    store_branch: "UBC",
    store_location_text: null,
    store_lookup: SAVE_ON_UBC_LOOKUP,
    items: [parsedItem()],
  };
  mocked.previewReceipt.mockResolvedValue(response);
  mocked.saveReceipt.mockResolvedValue(savedReceipt());
  render(<UploadPage />);
  await user.upload(screen.getByLabelText(/receipt image/i), new File(["r"], "IMG_4606.jpg", { type: "image/jpeg" }));
  await user.click(screen.getByRole("button", { name: /read receipt/i }));
  await screen.findByRole("button", { name: /save receipt/i });
  return user;
}

describe("[#5] Store lookup on upload", () => {
  ticketTest(5, "shows the address found by store-name lookup for confirmation", async () => {
    await readSaveOnReceipt();

    expect(screen.getByText(/5945 Berton Ave, Vancouver, BC V6S 0B3/)).toBeInTheDocument();
  });

  ticketTest(5, "saving sends the chain and the confirmed lookup", async () => {
    const user = await readSaveOnReceipt();

    await user.click(screen.getByRole("button", { name: /save receipt/i }));

    await waitFor(() => expect(mocked.saveReceipt).toHaveBeenCalled());
    expect(mocked.saveReceipt.mock.calls[0][0]).toEqual(
      expect.objectContaining({ store_chain: "Save-On-Foods", store_lookup: SAVE_ON_UBC_LOOKUP }),
    );
  });
});
