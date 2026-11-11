// #12 Upload page references the upload by its server-issued id. Locked acceptance tests.
//
// Page contract: saving sends the preview's upload_id and never a file path.
// Expected-failure ids: tests/expected-failures.txt (see the root CLAUDE.md).

import { render, screen, waitFor } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { describe, expect, vi } from "vitest";
import * as api from "@/lib/api";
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

describe("[#12] Upload id", () => {
  ticketTest(12, "saving references the server-issued upload id, not a path", async () => {
    const user = userEvent.setup();
    mocked.previewReceipt.mockResolvedValue(preview({ upload_id: "upl_server_42", image_path: "/tmp/should-not-be-sent.jpg" }));
    mocked.saveReceipt.mockResolvedValue(savedReceipt());
    render(<UploadPage />);
    await user.upload(screen.getByLabelText(/receipt image/i), new File(["r"], "IMG_4605.jpg", { type: "image/jpeg" }));
    await user.click(screen.getByRole("button", { name: /read receipt/i }));
    await user.click(await screen.findByRole("button", { name: /save receipt/i }));

    await waitFor(() => expect(mocked.saveReceipt).toHaveBeenCalled());
    const payload = mocked.saveReceipt.mock.calls[0][0];
    expect(payload.upload_id).toBe("upl_server_42");
    expect(payload.image_path ?? null).toBeNull();
  });
});
