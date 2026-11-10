"use client";

import { FormEvent, useState } from "react";
import { AlertTriangle, LocateFixed, MapPin, Search } from "lucide-react";
import Link from "next/link";
import { useAuth } from "@/components/AuthProvider";
import {
  CommunityPriceSummary,
  CompareResult,
  SearchLocation,
  SearchResult,
  compareItems,
  formatMoney,
  geocodePostalCode,
} from "@/lib/api";

export default function SearchPage() {
  const [query, setQuery] = useState("");
  const [location, setLocation] = useState<SearchLocation | null>(null);
  const [postalCode, setPostalCode] = useState("");
  const [radiusKm, setRadiusKm] = useState(10);
  const [result, setResult] = useState<CompareResult | null>(null);
  const [error, setError] = useState<string | null>(null);
  const [locationMessage, setLocationMessage] = useState<string | null>(null);
  const [hasSearched, setHasSearched] = useState(false);
  const [isSearching, setIsSearching] = useState(false);
  const [isLocating, setIsLocating] = useState(false);
  const { user, isLoading } = useAuth();

  async function handleSearch(event: FormEvent<HTMLFormElement>) {
    event.preventDefault();
    if (!query.trim()) {
      setError("Enter an item name to search.");
      return;
    }

    setError(null);
    setHasSearched(true);
    setIsSearching(true);

    try {
      setResult(await compareItems(query.trim(), { location, radiusKm }));
    } catch (err) {
      setError(err instanceof Error ? err.message : "Search failed");
    } finally {
      setIsSearching(false);
    }
  }

  function handleUseCurrentLocation() {
    if (!navigator.geolocation) {
      setError("Your browser does not support location lookup.");
      return;
    }

    setIsLocating(true);
    setError(null);
    setLocationMessage(null);
    navigator.geolocation.getCurrentPosition(
      (position) => {
        setLocation({
          latitude: position.coords.latitude,
          longitude: position.coords.longitude,
        });
        setLocationMessage("Using your current location for community prices.");
        setIsLocating(false);
      },
      () => {
        setError("Could not access your location. Try a postal code instead.");
        setIsLocating(false);
      },
      { enableHighAccuracy: false, timeout: 10000 },
    );
  }

  async function handlePostalCodeLookup() {
    if (!postalCode.trim()) {
      setError("Enter a postal code.");
      return;
    }

    setIsLocating(true);
    setError(null);
    setLocationMessage(null);
    try {
      setLocation(await geocodePostalCode(postalCode.trim()));
      setLocationMessage("Using your postal code for community prices.");
    } catch (err) {
      setError(err instanceof Error ? err.message : "Could not find that postal code.");
    } finally {
      setIsLocating(false);
    }
  }

  const hasUnreliableComparisons =
    result
      ? [...result.by_store, ...result.community_prices].some(
          (store) => !store.comparison_reliable,
        )
      : false;

  return (
    <div className="stack">
      <section className="page-title">
        <div>
          <h1>Search prices</h1>
          <p>
            Search your saved receipts and compare matching grocery prices from
            cheapest to most expensive.
          </p>
        </div>
      </section>

      {!isLoading && !user ? (
        <section className="panel stack">
          <p className="muted">Sign in to search saved prices.</p>
          <Link className="button" href="/account">
            Go to account
          </Link>
        </section>
      ) : null}

      {user ? (
        <section className="panel stack">
          <form className="form-row" onSubmit={handleSearch}>
            <input
              aria-label="Item search"
              type="search"
              placeholder="Mangos, milk, spinach..."
              value={query}
              onChange={(event) => setQuery(event.target.value)}
            />
            <button disabled={isSearching} type="submit">
              <Search size={18} aria-hidden="true" />
              {isSearching ? "Searching..." : "Search"}
            </button>
          </form>

          <div className="location-controls">
            <div>
              <label>
                Community radius
                <select
                  value={radiusKm}
                  onChange={(event) => setRadiusKm(Number(event.target.value))}
                >
                  <option value={5}>5 km</option>
                  <option value={10}>10 km</option>
                  <option value={25}>25 km</option>
                </select>
              </label>
            </div>
            <button
              className="secondary"
              disabled={isLocating}
              type="button"
              onClick={handleUseCurrentLocation}
            >
              <LocateFixed size={18} aria-hidden="true" />
              {isLocating ? "Finding..." : "Use current location"}
            </button>
            <div className="postal-code-row">
              <input
                aria-label="Postal code"
                placeholder="Postal code"
                value={postalCode}
                onChange={(event) => setPostalCode(event.target.value)}
              />
              <button
                className="secondary"
                disabled={isLocating}
                type="button"
                onClick={handlePostalCodeLookup}
              >
                <MapPin size={18} aria-hidden="true" />
                Use postal code
              </button>
            </div>
          </div>

          <p className="muted">
            My prices work without location. Community prices only appear after
            you provide a location for distance filtering.
          </p>
        </section>
      ) : null}

      {error ? <p className="error">{error}</p> : null}
      {locationMessage ? <p className="save-status">{locationMessage}</p> : null}
      {isSearching ? <p className="muted">Checking your saved prices...</p> : null}

      {result && !isSearching ? (
        <section className="stack">
          <div className="page-title compact">
            <div>
              <h1>{result.query}</h1>
              <p>
                My prices are from your receipts. Community prices are shared
                anonymously by other users.
              </p>
            </div>
          </div>

          {hasUnreliableComparisons ? (
            <p className="comparison-warning">
              <AlertTriangle size={18} aria-hidden="true" />
              Some results use total price because the receipt was missing size
              or weight details.
            </p>
          ) : null}

          <h2>My prices</h2>
          <section className="summary-grid">
            {result.by_store.length === 0 ? (
              <p className="empty-state">No saved prices found for that item.</p>
            ) : (
              result.by_store.map((store) => (
                <article className="stat" key={store.store_name}>
                  <span>{store.store_name}</span>
                  <strong>{formatComparisonPrice(store)}</strong>
                  <p className={store.comparison_reliable ? "muted" : "error"}>
                    {store.comparison_reliable
                      ? `${store.observations} purchase${store.observations === 1 ? "" : "s"}`
                      : "Missing size or weight details."}
                  </p>
                </article>
              ))
            )}
          </section>

          <SearchResultsTable results={result.matches} />

          <h2>Community prices</h2>
          <CommunityPrices hasLocation={Boolean(location)} prices={result.community_prices} />
        </section>
      ) : null}

      {hasSearched &&
      !isSearching &&
      result?.matches.length === 0 &&
      result.community_prices.length === 0 ? (
        <p className="muted">Upload more receipts to build your private price list.</p>
      ) : null}
    </div>
  );
}

function CommunityPrices({
  hasLocation,
  prices,
}: {
  hasLocation: boolean;
  prices: CommunityPriceSummary[];
}) {
  if (!hasLocation) {
    return (
      <p className="empty-state">
        Add your current location or postal code to see nearby community prices.
      </p>
    );
  }

  if (prices.length === 0) {
    return <p className="empty-state">No nearby shared community prices found yet.</p>;
  }

  return (
    <section className="community-prices">
      {prices.map((price) => (
        <article
          className="store-price-group"
          key={`${price.store_name}-${price.product_name}-${price.seen_at ?? "unknown"}`}
        >
          <header>
            <div>
              <h2>{price.store_name}</h2>
              <a className="maps-link" href={price.maps_url} target="_blank" rel="noreferrer">
                Show store in Maps
              </a>
            </div>
            <div className="store-price-metrics">
              <span>
                Most recent
                <strong>{formatCommunityComparisonPrice(price)}</strong>
              </span>
              <span>
                Distance
                <strong>{price.distance_km} km</strong>
              </span>
            </div>
          </header>
          <div className="community-price-detail">
            <span>
              Product
              <strong>{price.product_name}</strong>
            </span>
            <span>
              Total
              <strong>{formatMoney(price.price)}</strong>
            </span>
            <span>
              Seen
              <strong>{price.seen_at ?? "Recently"}</strong>
            </span>
            <span>
              Shared prices
              <strong>{price.observations}</strong>
            </span>
          </div>
          {!price.comparison_reliable ? (
            <p className="comparison-note">Compared by total price</p>
          ) : null}
        </article>
      ))}
    </section>
  );
}

function SearchResultsTable({ results }: { results: SearchResult[] }) {
  if (results.length === 0) {
    return null;
  }

  return (
    <div className="table-wrap">
      <table>
        <thead>
          <tr>
            <th>Item</th>
            <th>Store</th>
            <th>Quantity</th>
            <th>Date</th>
            <th className="numeric">Receipt unit price</th>
            <th className="numeric">Total</th>
            <th className="numeric">Comparison price</th>
          </tr>
        </thead>
        <tbody>
          {results.map((result) => (
            <tr key={result.item_id}>
              <td data-label="Item">{result.raw_item_name}</td>
              <td data-label="Store">{result.store_name}</td>
              <td data-label="Quantity">{formatQuantity(result.quantity, result.unit)}</td>
              <td data-label="Date">{result.purchased_at ?? "-"}</td>
              <td data-label="Receipt unit price" className="numeric">
                {formatSourceUnitPrice(result)}
              </td>
              <td data-label="Total" className="numeric">{formatMoney(result.price)}</td>
              <td data-label="Comparison price" className="numeric">
                <span className={result.comparison_reliable ? "" : "unreliable-price"}>
                  {formatItemComparison(result)}
                </span>
                {!result.comparison_reliable ? (
                  <small className="comparison-note">Compared by total price</small>
                ) : null}
              </td>
            </tr>
          ))}
        </tbody>
      </table>
    </div>
  );
}

function formatCommunityComparisonPrice(price: CommunityPriceSummary): string {
  if (price.unit_price !== null && price.unit_price_label) {
    return `${formatMoney(price.unit_price)} ${price.unit_price_label}`;
  }
  return `${formatMoney(price.comparison_price)} total`;
}

function formatComparisonPrice(store: CompareResult["by_store"][number]): string {
  if (store.lowest_unit_price !== null && store.lowest_unit_price_label) {
    return `${formatMoney(store.lowest_unit_price)} ${store.lowest_unit_price_label}`;
  }
  return `${formatMoney(store.comparison_price)} total`;
}

function formatSourceUnitPrice(result: SearchResult): string {
  if (result.source_unit_price !== null && result.source_unit_price_unit) {
    return `${formatMoney(result.source_unit_price)} / ${result.source_unit_price_unit}`;
  }
  return "-";
}

function formatItemComparison(result: SearchResult): string {
  if (result.unit_price !== null && result.unit_price_label) {
    return `${formatMoney(result.unit_price)} ${result.unit_price_label}`;
  }
  return `${formatMoney(result.price)} total`;
}

function formatQuantity(quantity: number | null, unit: string | null): string {
  if (quantity === null && !unit) return "-";
  return [quantity, unit].filter(Boolean).join(" ");
}
