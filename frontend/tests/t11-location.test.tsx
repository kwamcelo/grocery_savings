// #11 Location-aware search page. Locked acceptance tests.
//
// Page contract: location is requested (navigator.geolocation) when the page opens and
// sent with compareProductPrices ({ location, radiusKm }); if declined, a "Postal code"
// textbox and a button named /use postal code/i look it up with geocodePostalCode. A
// "Radius" select offers 5, 10 and 25 km (option values "5", "10", "25") for both private
// and community results. Cards say "x km away", stay in the API's (price) order, and
// stores with unknown location are in a region named /distance unknown/i.
// Expected-failure ids: tests/expected-failures.txt (see the root CLAUDE.md).

import { render, screen, waitFor, within } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { describe, expect, vi } from "vitest";
import * as api from "@/lib/api";
import SearchPage from "@/app/search/page";
import { acceptanceTests } from "./acceptance";
import { comparison, denyGeolocation, grantGeolocation, product, storePrice } from "./fixtures";

vi.mock("@/lib/api", async (importOriginal) => ({
  ...(await importOriginal<object>()),
  ...(await import("./fixtures")).apiMocks(),
}));
vi.mock("@/components/AuthProvider", async () => (await import("./fixtures")).authProviderMock);
vi.mock("next/navigation", async () => (await import("./fixtures")).nextNavigationMock);

const ticketTest = acceptanceTests(import.meta.url);
const mocked = vi.mocked(api);

const CUCUMBER = product({ product_id: 3, name: "Long English Cucumber", group_name: "Cucumber" });
const SAVE_ON_FAR_CHEAP = storePrice({
  store_id: 3, store_name: "Save-On-Foods UBC", chain: "Save-On-Foods", branch: "UBC",
  unit_basis: "item", headline_unit_price: 0.99, distance_km: 10.5,
});
const CITY_NEAR = storePrice({
  store_id: 5, store_name: "City Avenue Market - Commercial Dr", chain: "City Avenue Market",
  unit_basis: "item", headline_unit_price: 1.49, distance_km: 3.2,
});
const KIMS_NEAREST = storePrice({
  store_id: 2, store_name: "Kim's Mart", chain: "Kim's Mart",
  unit_basis: "item", headline_unit_price: 1.5, distance_km: 0.4,
});
const CORNER_UNKNOWN = storePrice({
  store_id: 11, store_name: "Corner Grocer", chain: "Corner Grocer", address: null,
  unit_basis: "item", headline_unit_price: 0.5, distance_km: null,
});

function nearbyComparison() {
  return comparison({
    product: CUCUMBER,
    location_applied: true,
    radius_km: 25,
    exact: [SAVE_ON_FAR_CHEAP, CITY_NEAR, KIMS_NEAREST],
    distance_unknown: [CORNER_UNKNOWN],
  });
}

async function searchCucumber(user: ReturnType<typeof userEvent.setup>) {
  mocked.findProducts.mockResolvedValue({ query: "cucumber", products: [CUCUMBER] });
  mocked.compareProductPrices.mockResolvedValue(nearbyComparison());
  await user.type(await screen.findByRole("searchbox", { name: /search/i }), "cucumber{enter}");
  await waitFor(() => expect(mocked.compareProductPrices).toHaveBeenCalled());
}

describe("[#11] Location-aware search", () => {
  ticketTest(11, "asks for the location when the page opens", async () => {
    const geolocation = grantGeolocation(49.2627, -123.0924);

    render(<SearchPage />);

    await waitFor(() => expect(geolocation.getCurrentPosition).toHaveBeenCalled());
    expect(mocked.compareProductPrices).not.toHaveBeenCalled();
  });

  ticketTest(11, "sends the location and radius with the search", async () => {
    grantGeolocation(49.2627, -123.0924);
    const user = userEvent.setup();
    render(<SearchPage />);

    await searchCucumber(user);

    const options = mocked.compareProductPrices.mock.calls.at(-1)?.[1];
    expect(options?.location).toEqual({ latitude: 49.2627, longitude: -123.0924 });
    expect([5, 10, 25]).toContain(options?.radiusKm);
  });

  ticketTest(11, "falls back to a postal code when location is declined", async () => {
    denyGeolocation();
    mocked.geocodePostalCode.mockResolvedValue({ latitude: 49.26, longitude: -123.1 });
    const user = userEvent.setup();
    render(<SearchPage />);

    await user.type(await screen.findByRole("textbox", { name: /postal code/i }), "V5T 1X4");
    await user.click(screen.getByRole("button", { name: /use postal code/i }));
    await waitFor(() => expect(mocked.geocodePostalCode).toHaveBeenCalledWith("V5T 1X4"));
    await searchCucumber(user);

    expect(mocked.compareProductPrices.mock.calls.at(-1)?.[1]?.location).toEqual({ latitude: 49.26, longitude: -123.1 });
  });

  ticketTest(11, "one radius selector of 5, 10 or 25 km re-runs the search", async () => {
    grantGeolocation(49.2627, -123.0924);
    const user = userEvent.setup();
    render(<SearchPage />);
    await searchCucumber(user);

    const radius = screen.getByRole("combobox", { name: /radius/i });
    expect(within(radius).getAllByRole("option").map((option) => (option as HTMLOptionElement).value)).toEqual(["5", "10", "25"]);
    await user.selectOptions(radius, "5");

    await waitFor(() =>
      expect(mocked.compareProductPrices).toHaveBeenLastCalledWith(3, expect.objectContaining({ radiusKm: 5 })),
    );
  });

  ticketTest(11, "cards say how far away the store is and stay sorted by price", async () => {
    grantGeolocation(49.2627, -123.0924);
    const user = userEvent.setup();
    render(<SearchPage />);
    await searchCucumber(user);

    const ranked = within(await screen.findByRole("region", { name: /prices for/i })).getAllByRole("article");
    expect(ranked.map((card) => card.getAttribute("aria-label") ?? card.textContent)).toEqual([
      expect.stringMatching(/save-on-foods/i),
      expect.stringMatching(/city avenue/i),
      expect.stringMatching(/kim's mart/i),
    ]);
    expect(within(ranked[0]).getByText(/10\.5 km away/i)).toBeInTheDocument();
    expect(within(ranked[1]).getByText(/3\.2 km away/i)).toBeInTheDocument();
  });

  ticketTest(11, "stores with unknown location are shown in their own group", async () => {
    grantGeolocation(49.2627, -123.0924);
    const user = userEvent.setup();
    render(<SearchPage />);
    await searchCucumber(user);

    const unknown = await screen.findByRole("region", { name: /distance unknown/i });
    const card = within(unknown).getByRole("article", { name: /corner grocer/i });
    expect(within(card).queryByText(/km away/i)).not.toBeInTheDocument();
    expect(
      within(screen.getByRole("region", { name: /prices for/i })).queryByRole("article", { name: /corner grocer/i }),
    ).not.toBeInTheDocument();
  });
});
