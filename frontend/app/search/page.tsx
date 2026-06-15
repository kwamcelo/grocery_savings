"use client";

import { FormEvent, useState } from "react";
import { AlertTriangle, Search } from "lucide-react";
import Link from "next/link";
import { useAuth } from "@/components/AuthProvider";
import { CompareResult, SearchResult, compareItems, formatMoney } from "@/lib/api";

export default function SearchPage() {
  const [query, setQuery] = useState("");
  const [result, setResult] = useState<CompareResult | null>(null);
  const [error, setError] = useState<string | null>(null);
  const [hasSearched, setHasSearched] = useState(false);
  const [isSearching, setIsSearching] = useState(false);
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
      setResult(await compareItems(query.trim()));
    } catch (err) {
      setError(err instanceof Error ? err.message : "Search failed");
    } finally {
      setIsSearching(false);
    }
  }

  const hasUnreliableComparisons =
    result?.by_store.some((store) => !store.comparison_reliable) ?? false;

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
      ) : null}

      {error ? <p className="error">{error}</p> : null}
      {isSearching ? <p className="muted">Checking your saved prices...</p> : null}

      {result && !isSearching ? (
        <section className="stack">
          <div className="page-title compact">
            <div>
              <h1>{result.query}</h1>
              <p>
                Results are sorted by the best comparable price found in your
                receipts.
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
        </section>
      ) : null}

      {hasSearched && !isSearching && result?.matches.length === 0 ? (
        <p className="muted">Upload more receipts to build your private price list.</p>
      ) : null}
    </div>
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
