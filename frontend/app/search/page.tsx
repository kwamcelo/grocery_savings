"use client";

import { FormEvent, useId, useState } from "react";
import Link from "next/link";
import { Search } from "lucide-react";
import { useAuth } from "@/components/AuthProvider";
import {
  ComparePricesOptions,
  ProductCandidate,
  ProductPriceComparison,
  StorePrice,
  UnitBasis,
  compareProductPrices,
  findProducts,
  formatMoney,
} from "@/lib/api";

// Product-first search (#7): type a query, pick the exact variant (skipped when only one
// matches), then see each store's price for it as cards, in the sections the API returns.
//
// Extension points:
// - #8 deals / paid-regular toggle and #9 shelf price: add fields to `options` and render
//   their controls above the results; `runComparison` re-queries with the new options.
// - #10 move to another group: add an action to `PriceCard` (its `most_recent.item_id`).
// - #11 location: request the location on open, put it and the radius in `options`, add a
//   "Distance unknown" entry to `sectionsOf` and the distance line to `PriceCard`.

type Section = {
  key: string;
  title: string;
  entries: StorePrice[];
  empty?: string;
  kind: "ranked" | "total";
};

function sectionsOf(comparison: ProductPriceComparison): Section[] {
  const sections: Section[] = [
    {
      key: "exact",
      title: `Prices for ${comparison.product.name}`,
      entries: comparison.exact,
      empty: "No comparable prices for this product yet.",
      kind: "ranked",
    },
    { key: "same_group", title: "Other variants", entries: comparison.same_group, kind: "ranked" },
    { key: "cant_compare", title: "Can't compare", entries: comparison.cant_compare, kind: "total" },
    {
      key: "community",
      title: "Community prices",
      entries: comparison.community,
      empty: "No shared community prices nearby.",
      kind: "ranked",
    },
  ];
  return sections.filter((section) => section.entries.length > 0 || section.empty);
}

export default function SearchPage() {
  const { user, isLoading } = useAuth();
  const [query, setQuery] = useState("");
  const [products, setProducts] = useState<ProductCandidate[] | null>(null);
  const [selected, setSelected] = useState<ProductCandidate | null>(null);
  const [comparison, setComparison] = useState<ProductPriceComparison | null>(null);
  // Request options shared by every comparison (#8 price basis, #9 shelf, #11 location).
  const [options] = useState<ComparePricesOptions>({});
  const [error, setError] = useState<string | null>(null);
  const [isSearching, setIsSearching] = useState(false);
  const [isComparing, setIsComparing] = useState(false);

  async function runComparison(product: ProductCandidate, nextOptions: ComparePricesOptions = options) {
    setSelected(product);
    setIsComparing(true);
    setError(null);
    try {
      setComparison(await compareProductPrices(product.product_id, nextOptions));
    } catch (err) {
      setComparison(null);
      setError(err instanceof Error ? err.message : "Could not compare prices.");
    } finally {
      setIsComparing(false);
    }
  }

  async function handleSearch(event: FormEvent<HTMLFormElement>) {
    event.preventDefault();
    const trimmed = query.trim();
    if (!trimmed) {
      setError("Type a product to search for.");
      return;
    }

    setError(null);
    setIsSearching(true);
    setSelected(null);
    setComparison(null);
    try {
      const found = (await findProducts(trimmed)).products;
      setProducts(found);
      if (found.length === 1) {
        await runComparison(found[0]);
      }
    } catch (err) {
      setProducts(null);
      setError(err instanceof Error ? err.message : "Search failed.");
    } finally {
      setIsSearching(false);
    }
  }

  if (!isLoading && !user) {
    return (
      <div className="stack search-page">
        <h1>Search prices</h1>
        <section className="panel stack">
          <p className="muted">Sign in to search your saved prices.</p>
          <Link className="button" href="/account">
            Go to account
          </Link>
        </section>
      </div>
    );
  }

  return (
    <div className="stack search-page">
      <form className="search-box" role="search" onSubmit={handleSearch}>
        <input
          aria-label="Search products"
          type="search"
          inputMode="search"
          autoComplete="off"
          placeholder="Ginger, tomatoes, milk..."
          value={query}
          onChange={(event) => setQuery(event.target.value)}
        />
        <button aria-label="Run search" disabled={isSearching} type="submit">
          <Search size={22} aria-hidden="true" />
        </button>
      </form>

      {error ? <p className="error">{error}</p> : null}
      {isSearching ? <p className="muted">Searching your products...</p> : null}

      {products && products.length === 0 && !isSearching ? (
        <p className="empty-state">No products match. Upload receipts to build your price list.</p>
      ) : null}

      {products && products.length > 1 ? (
        <ProductPicker products={products} selectedId={selected?.product_id ?? null} onPick={runComparison} />
      ) : null}

      {isComparing ? <p className="muted">Comparing stores...</p> : null}

      {comparison && !isComparing
        ? sectionsOf(comparison).map((section) => <ResultSection key={section.key} section={section} />)
        : null}
    </div>
  );
}

function ProductPicker({
  products,
  selectedId,
  onPick,
}: {
  products: ProductCandidate[];
  selectedId: number | null;
  onPick: (product: ProductCandidate) => void;
}) {
  return (
    <section className="product-picker" aria-label="Pick the exact product">
      <p className="muted">Which one are you looking at?</p>
      <ul>
        {products.map((product) => {
          const details = [product.brand, ...describeAttributes(product.attributes)].filter(Boolean).join(", ");
          return (
            <li key={product.product_id}>
              <button
                className={product.product_id === selectedId ? "picker-option selected" : "picker-option"}
                type="button"
                onClick={() => onPick(product)}
              >
                <strong>{product.name}</strong>
                <small>
                  {[product.group_name, details, purchasesLabel(product.observations)].filter(Boolean).join(" · ")}
                </small>
              </button>
            </li>
          );
        })}
      </ul>
    </section>
  );
}

function ResultSection({ section }: { section: Section }) {
  const headingId = useId();
  return (
    <section className="result-section" aria-labelledby={headingId}>
      <h2 id={headingId}>{section.title}</h2>
      {section.entries.length === 0 ? (
        <p className="empty-state">{section.empty}</p>
      ) : (
        <ol className="price-cards">
          {section.entries.map((entry) => (
            <li key={`${entry.store_id}-${entry.product_id}-${entry.unit_basis ?? "total"}`}>
              <PriceCard entry={entry} kind={section.kind} />
            </li>
          ))}
        </ol>
      )}
    </section>
  );
}

function PriceCard({ entry, kind }: { entry: StorePrice; kind: Section["kind"] }) {
  const recent = entry.most_recent;
  const variant = entry.tags.length > 0 ? `${entry.product_name} · ${entry.tags.join(", ")}` : null;
  return (
    <article className="price-card" aria-label={entry.store_name}>
      <header>
        <h3>{entry.store_name}</h3>
        {kind === "ranked" && entry.headline_unit_price !== null && entry.unit_basis ? (
          <strong className="headline-price">{unitPrice(entry.headline_unit_price, entry.unit_basis)}</strong>
        ) : (
          <strong className="headline-price">{`${formatMoney(recent.price)} total`}</strong>
        )}
      </header>
      {variant ? <p className="variant-tags">{variant}</p> : null}
      <p className="price-meta">
        <span>{recent.purchased_at ? `Bought ${timeAgo(recent.purchased_at)}` : "Purchase date unknown"}</span>
        {kind === "ranked" && entry.lowest_unit_price !== null && entry.unit_basis ? (
          <span>{`Lowest ${unitPrice(entry.lowest_unit_price, entry.unit_basis)}`}</span>
        ) : null}
        <span>{purchasesLabel(entry.observations)}</span>
      </p>
    </article>
  );
}

const BASIS_LABELS: Record<UnitBasis, string> = { kg: "kg", l: "L", item: "item" };

function unitPrice(value: number, basis: UnitBasis): string {
  return `${formatMoney(value)} / ${BASIS_LABELS[basis]}`;
}

function purchasesLabel(count: number): string {
  return `${count} purchase${count === 1 ? "" : "s"}`;
}

function describeAttributes(attributes: ProductCandidate["attributes"]): string[] {
  const size = attributes.size;
  return Object.entries(attributes).flatMap(([key, value]) => {
    if (value === null || value === false || value === "" || key === "size_unit") return [];
    if (key === "size") return [`${size}${attributes.size_unit ? ` ${attributes.size_unit}` : ""}`];
    if (value === true) return [key.replace(/_/g, " ")];
    return [String(value)];
  });
}

/** "today", "yesterday", "3 days ago", "2 weeks ago", "4 months ago", "1 year ago". */
function timeAgo(isoDate: string, now: Date = new Date()): string {
  const [year, month, day] = isoDate.split("-").map(Number);
  const then = new Date(year, month - 1, day);
  const today = new Date(now.getFullYear(), now.getMonth(), now.getDate());
  const days = Math.round((today.getTime() - then.getTime()) / 86_400_000);
  if (days <= 0) return "today";
  if (days === 1) return "yesterday";
  const plural = (count: number, unit: string) => `${count} ${unit}${count === 1 ? "" : "s"} ago`;
  if (days < 7) return plural(days, "day");
  if (days < 30) return plural(Math.floor(days / 7), "week");
  if (days < 365) return plural(Math.floor(days / 30), "month");
  return plural(Math.floor(days / 365), "year");
}
