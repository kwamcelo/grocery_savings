"use client";

import { useId } from "react";
import { ChevronDown, ChevronRight, Trash2 } from "lucide-react";
import { Attributes, ParsedReceiptItem, formatMoney } from "@/lib/api";

/** One receipt line on the upload review (#4): group, brand and attributes are editable. */
export type ReviewLine = {
  name: string;
  quantity: string;
  unit: string;
  unitPrice: string;
  unitPriceUnit: string;
  price: string;
  regularPrice: string;
  deal: string;
  group: string;
  brand: string;
  attributes: Attributes;
  attributesText: string;
  source_line: string | null;
  needsReview: boolean;
  reviewReasons: string[];
  expanded: boolean;
};

const REVIEW_REASON_TEXT: Record<string, string> = {
  low_confidence: "unsure what this line is",
  new_group: "group is new to the catalog",
  alias_conflict: "differs from how you grouped this line before",
};

export function reviewLineFromParsed(item: ParsedReceiptItem): ReviewLine {
  const attributes = item.attributes ?? {};
  return {
    name: item.name,
    quantity: item.quantity ?? "",
    unit: item.unit ?? "",
    unitPrice: item.unit_price === null ? "" : String(item.unit_price),
    unitPriceUnit: item.unit_price_unit ?? "",
    price: String(item.price),
    regularPrice: item.regular_price === null ? "" : String(item.regular_price),
    deal: item.deal ?? "",
    group: item.group ?? "",
    brand: item.brand ?? "",
    attributes,
    attributesText: formatAttributes(attributes),
    source_line: item.line,
    needsReview: item.needs_review,
    reviewReasons: item.review_reasons ?? [],
    // Uncertain lines start expanded; confident ones collapsed (still editable).
    expanded: item.needs_review,
  };
}

export function emptyReviewLine(): ReviewLine {
  return {
    name: "",
    quantity: "",
    unit: "",
    unitPrice: "",
    unitPriceUnit: "",
    price: "",
    regularPrice: "",
    deal: "",
    group: "",
    brand: "",
    attributes: {},
    attributesText: "",
    source_line: null,
    needsReview: false,
    reviewReasons: [],
    expanded: true,
  };
}

/** {organic: true, variety: "yellow", size: 355} -> "organic, variety: yellow, size: 355" */
export function formatAttributes(attributes: Attributes): string {
  return Object.entries(attributes)
    .filter(([, value]) => value !== null && value !== false && value !== "")
    .map(([key, value]) => (value === true ? key : `${key}: ${value}`))
    .join(", ");
}

/** The inverse of formatAttributes: "organic, size: 355" -> {organic: true, size: 355}. */
export function parseAttributes(text: string): Attributes {
  const attributes: Attributes = {};
  for (const part of text.split(",")) {
    const [rawKey, ...rest] = part.split(":");
    const key = rawKey.trim().toLowerCase().replace(/\s+/g, "_");
    if (!key) continue;
    const rawValue = rest.join(":").trim();
    if (!rawValue) {
      attributes[key] = true;
    } else if (/^-?\d+(\.\d+)?$/.test(rawValue)) {
      attributes[key] = Number(rawValue);
    } else {
      attributes[key] = rawValue;
    }
  }
  return attributes;
}

type Props = {
  line: ReviewLine;
  onChange: (patch: Partial<ReviewLine>) => void;
  onRemove: () => void;
};

export function ReceiptLineEditor({ line, onChange, onRemove }: Props) {
  const title = line.name || "New item";
  const price = Number(line.price);
  const idPrefix = useId();
  const fieldId = (field: string) => `${idPrefix}-${field}`;

  return (
    <article className={line.needsReview ? "line-card flagged" : "line-card"}>
      <div className="line-card-header">
        <button
          aria-expanded={line.expanded}
          className="line-toggle"
          type="button"
          onClick={() => onChange({ expanded: !line.expanded })}
        >
          {line.expanded ? (
            <ChevronDown size={16} aria-hidden="true" />
          ) : (
            <ChevronRight size={16} aria-hidden="true" />
          )}
          <span className="line-title">{title}</span>
          <span className="line-summary">
            {line.group || "No group"}
            {line.brand ? ` · ${line.brand}` : ""}
          </span>
          <span className="line-price">{Number.isFinite(price) && line.price ? formatMoney(price) : ""}</span>
        </button>
        <button aria-label="Remove item" className="icon-button" type="button" onClick={onRemove}>
          <Trash2 size={16} aria-hidden="true" />
        </button>
      </div>

      {line.needsReview ? (
        <p className="review-badge">
          Needs review
          {line.reviewReasons.length > 0
            ? `: ${line.reviewReasons.map((reason) => REVIEW_REASON_TEXT[reason] ?? reason).join("; ")}`
            : ""}
        </p>
      ) : null}

      {line.deal && !line.expanded ? (
        <p className="line-deal">
          {line.deal}
          {line.regularPrice ? ` (regular ${formatMoney(Number(line.regularPrice))})` : ""}
        </p>
      ) : null}

      {line.expanded ? (
        <div className="line-fields">
          <label htmlFor={fieldId("name")}>
            Item name
            <input id={fieldId("name")} value={line.name} onChange={(event) => onChange({ name: event.target.value })} />
          </label>
          <label htmlFor={fieldId("group")}>
            Group
            <input
              id={fieldId("group")}
              placeholder="e.g. Ginger"
              value={line.group}
              onChange={(event) => onChange({ group: event.target.value })}
            />
          </label>
          <label htmlFor={fieldId("brand")}>
            Brand
            <input id={fieldId("brand")} value={line.brand} onChange={(event) => onChange({ brand: event.target.value })} />
          </label>
          <label htmlFor={fieldId("attributes")}>
            Attributes
            <input
              id={fieldId("attributes")}
              placeholder="organic, size: 355, size_unit: ml"
              value={line.attributesText}
              onChange={(event) =>
                onChange({ attributesText: event.target.value, attributes: parseAttributes(event.target.value) })
              }
            />
          </label>
          <label htmlFor={fieldId("quantity")}>
            Quantity
            <input
              id={fieldId("quantity")}
              value={line.quantity}
              onChange={(event) => onChange({ quantity: event.target.value })}
            />
          </label>
          <label htmlFor={fieldId("unit")}>
            Unit
            <input id={fieldId("unit")} value={line.unit} onChange={(event) => onChange({ unit: event.target.value })} />
          </label>
          <label htmlFor={fieldId("unit-price")}>
            Price per unit
            <input
              id={fieldId("unit-price")}
              min="0"
              step="0.01"
              type="number"
              value={line.unitPrice}
              onChange={(event) => onChange({ unitPrice: event.target.value })}
            />
          </label>
          <label htmlFor={fieldId("per")}>
            Per
            <input
              id={fieldId("per")}
              placeholder={line.unit || "lb"}
              value={line.unitPriceUnit}
              onChange={(event) => onChange({ unitPriceUnit: event.target.value })}
            />
          </label>
          <label htmlFor={fieldId("price")}>
            Price paid
            <input
              id={fieldId("price")}
              min="0"
              step="0.01"
              type="number"
              value={line.price}
              onChange={(event) => onChange({ price: event.target.value })}
            />
          </label>
          <label htmlFor={fieldId("regular-price")}>
            Regular price
            <input
              id={fieldId("regular-price")}
              min="0"
              step="0.01"
              type="number"
              value={line.regularPrice}
              onChange={(event) => onChange({ regularPrice: event.target.value })}
            />
          </label>
          <label htmlFor={fieldId("deal")}>
            Deal
            <input
              id={fieldId("deal")}
              placeholder="e.g. 2 for $5.00"
              value={line.deal}
              onChange={(event) => onChange({ deal: event.target.value })}
            />
          </label>
          {line.source_line ? <p className="muted line-source">Printed: {line.source_line}</p> : null}
        </div>
      ) : null}
    </article>
  );
}
