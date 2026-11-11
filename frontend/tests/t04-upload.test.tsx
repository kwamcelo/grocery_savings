// #4 Upload page: grouped lines, only uncertain ones expanded. Locked acceptance tests.
//
// Page contract: file input labelled /receipt image/i, button /read receipt/i, then a
// review with a /save receipt/i button. A flagged line (needs_review) is expanded and
// says "Needs review", with editable textboxes named /group/i and /brand/i. A confident
// line is collapsed to a button named with the item (aria-expanded=false) that expands
// it into the same editable fields. A flagged purchase date asks to check/confirm the
// date. Saving sends each line's group, brand, attributes, regular price and deal.
// Expected-failure ids: tests/expected-failures.txt (see the root CLAUDE.md).

import { render, screen, waitFor } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { describe, expect, vi } from "vitest";
import * as api from "@/lib/api";
import type { ReceiptPreviewResponse, SaveReceiptRequest } from "@/lib/api";
import UploadPage from "@/app/upload/page";
import { acceptanceTests } from "./acceptance";
import { preview, savedReceipt } from "./fixtures";

vi.mock("@/lib/api", async (importOriginal) => ({
  ...(await importOriginal<object>()),
  ...(await import("./fixtures")).apiMocks(),
}));
vi.mock("@/components/AuthProvider", async () => (await import("./fixtures")).authProviderMock);
vi.mock("next/navigation", async () => (await import("./fixtures")).nextNavigationMock);

const ticketTest = acceptanceTests(import.meta.url);
const mocked = vi.mocked(api);

async function readReceipt(response: ReceiptPreviewResponse = preview()) {
  const user = userEvent.setup();
  mocked.previewReceipt.mockResolvedValue(response);
  mocked.saveReceipt.mockResolvedValue(savedReceipt());
  render(<UploadPage />);
  await user.upload(
    screen.getByLabelText(/receipt image/i),
    new File(["receipt"], "IMG_4254.jpg", { type: "image/jpeg" }),
  );
  await user.click(screen.getByRole("button", { name: /read receipt/i }));
  await screen.findByRole("button", { name: /save receipt/i });
  return user;
}

function groupValues(): string[] {
  return screen.queryAllByRole("textbox", { name: /group/i }).map((box) => (box as HTMLInputElement).value);
}

async function savedPayload(): Promise<SaveReceiptRequest> {
  await waitFor(() => expect(mocked.saveReceipt).toHaveBeenCalled());
  return mocked.saveReceipt.mock.calls.at(-1)![0];
}

describe("[#4] Upload review", () => {
  ticketTest(4, "flagged lines are expanded and marked for review", async () => {
    await readReceipt();

    expect(screen.getAllByText(/needs review/i).length).toBeGreaterThan(0);
    expect(groupValues()).toEqual(["Meat"]);
    expect(screen.getAllByRole("textbox", { name: /brand/i })).toHaveLength(1);
  });

  ticketTest(4, "confident lines are collapsed but can be expanded and edited", async () => {
    const user = await readReceipt();

    const potato = screen.getByRole("button", { name: /yellow potato/i, expanded: false });
    expect(screen.getByRole("button", { name: /kobe melon cream soda/i, expanded: false })).toBeInTheDocument();
    await user.click(potato);

    expect(screen.getByRole("button", { name: /yellow potato/i, expanded: true })).toBeInTheDocument();
    expect(groupValues()).toEqual(expect.arrayContaining(["Meat", "Potato"]));
  });

  ticketTest(4, "saving sends group, brand, attributes, regular price and deal for every line", async () => {
    const user = await readReceipt();

    await user.click(screen.getByRole("button", { name: /save receipt/i }));

    const payload = await savedPayload();
    expect(payload.items).toEqual([
      expect.objectContaining({ source_line: "MEAT 9.74", group: "Meat", price: 9.74 }),
      expect.objectContaining({ name: "Yellow Potato", group: "Potato", attributes: { variety: "yellow" }, regular_price: 3.26, deal: null }),
      expect.objectContaining({ group: "Cream Soda", brand: "Kobe", price: 2.99, regular_price: 3.98, deal: "2 for $2.99" }),
    ]);
  });

  ticketTest(4, "a corrected group is what gets saved", async () => {
    const user = await readReceipt();

    const group = screen.getByRole("textbox", { name: /group/i });
    await user.clear(group);
    await user.type(group, "Pork");
    await user.click(screen.getByRole("button", { name: /save receipt/i }));

    const payload = await savedPayload();
    expect(payload.items[0]).toEqual(expect.objectContaining({ source_line: "MEAT 9.74", group: "Pork" }));
  });

  ticketTest(4, "an implausible purchase date asks to be confirmed", async () => {
    const response = preview();
    response.parsed = { ...response.parsed, purchased_at: "2024-05-27", purchased_at_needs_review: true };

    await readReceipt(response);

    expect(screen.getByText(/(check|confirm).*date/i)).toBeInTheDocument();
  });
});
