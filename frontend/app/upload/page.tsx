"use client";

import { FormEvent, useState } from "react";
import { Plus, ReceiptText, Save, Upload } from "lucide-react";
import Link from "next/link";
import { useAuth } from "@/components/AuthProvider";
import {
  ReceiptLineEditor,
  ReviewLine,
  emptyReviewLine,
  reviewLineFromParsed,
} from "@/components/ReceiptLineEditor";
import {
  Receipt,
  ReceiptPreviewResponse,
  formatMoney,
  previewReceipt,
  saveReceipt,
} from "@/lib/api";

type ReviewItem = ReviewLine;

export default function UploadPage() {
  const [file, setFile] = useState<File | null>(null);
  const [preview, setPreview] = useState<ReceiptPreviewResponse | null>(null);
  const [storeName, setStoreName] = useState("");
  const [storeLocation, setStoreLocation] = useState("");
  const [purchasedAt, setPurchasedAt] = useState("");
  const [items, setItems] = useState<ReviewItem[]>([]);
  const [savedReceipt, setSavedReceipt] = useState<Receipt | null>(null);
  const [isUploading, setIsUploading] = useState(false);
  const [isSaving, setIsSaving] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const { user, isLoading } = useAuth();

  async function handleUpload(event: FormEvent<HTMLFormElement>) {
    event.preventDefault();
    if (!file) return;

    setIsUploading(true);
    setError(null);
    setPreview(null);
    setSavedReceipt(null);

    try {
      const result = await previewReceipt(file);
      setPreview(result);
      setStoreName(result.parsed.store_name);
      setStoreLocation(result.parsed.store_location_text ?? "");
      setPurchasedAt(result.parsed.purchased_at ?? "");
      setItems(result.parsed.items.map(reviewLineFromParsed));
    } catch (err) {
      setError(err instanceof Error ? err.message : "Upload failed");
    } finally {
      setIsUploading(false);
    }
  }

  async function handleSave() {
    if (!preview) return;

    if (!storeName.trim()) {
      setError("Store name is required before saving.");
      return;
    }

    const correctedItems = items
      .filter((item) => item.name.trim() && item.price.trim())
      .map((item) => ({
        name: item.name.trim(),
        quantity: item.quantity.trim() || null,
        unit: item.unit.trim() || null,
        unit_price: item.unitPrice.trim() ? Number(item.unitPrice) : null,
        unit_price_unit: item.unitPriceUnit.trim() || null,
        price: Number(item.price),
        source_line: item.source_line,
        group: item.group.trim() || null,
        brand: item.brand.trim() || null,
        attributes: item.attributes,
        regular_price: item.regularPrice.trim() ? Number(item.regularPrice) : null,
        deal: item.deal.trim() || null,
        normalized_product_id: null,
        reject_normalization_suggestion: false,
      }));

    if (correctedItems.length === 0) {
      setError("Add at least one item with a name and price before saving.");
      return;
    }

    if (
      correctedItems.some(
        (item) =>
          !Number.isFinite(item.price) ||
          item.price < 0 ||
          (item.regular_price !== null && (!Number.isFinite(item.regular_price) || item.regular_price < 0)) ||
          (item.unit_price !== null && (!Number.isFinite(item.unit_price) || item.unit_price < 0)),
      )
    ) {
      setError("Each item price and unit price must be valid non-negative numbers.");
      return;
    }

    if (
      correctedItems.some(
        (item) => item.unit_price !== null && !item.unit_price_unit && !item.unit,
      )
    ) {
      setError("Unit price needs a unit, such as lb, kg, L, ml, or ct.");
      return;
    }

    setIsSaving(true);
    setError(null);

    try {
      const receipt = await saveReceipt({
        store_name: storeName,
        store_location_text: storeLocation || null,
        purchased_at: purchasedAt || null,
        image_path: preview.image_path,
        original_filename: preview.original_filename,
        raw_text: preview.extracted_text,
        share_prices_publicly: false,
        items: correctedItems,
      });
      setSavedReceipt(receipt);
    } catch (err) {
      setError(err instanceof Error ? err.message : "Save failed");
    } finally {
      setIsSaving(false);
    }
  }

  function updateItem(index: number, patch: Partial<ReviewItem>) {
    setItems((current) =>
      current.map((item, itemIndex) => (itemIndex === index ? { ...item, ...patch } : item)),
    );
  }

  function removeItem(index: number) {
    setItems((current) => current.filter((_, itemIndex) => itemIndex !== index));
  }

  function addItem() {
    setItems((current) => [...current, emptyReviewLine()]);
  }

  return (
    <div className="stack">
      <section className="page-title">
        <div>
          <h1>Upload a receipt</h1>
          <p>
            Add a receipt photo or PDF, check the items we found, and fix anything that
            does not look right.
          </p>
        </div>
      </section>

      {!isLoading && !user ? (
        <section className="panel stack">
          <p className="muted">Sign in before adding receipts.</p>
          <Link className="button" href="/account">
            Go to account
          </Link>
        </section>
      ) : null}

      {user ? (
        <form className="upload-box" onSubmit={handleUpload}>
          <input
            aria-label="Receipt image"
            accept="image/*,application/pdf,.pdf"
            type="file"
            onChange={(event) => setFile(event.target.files?.[0] ?? null)}
          />
          <button disabled={!file || isUploading} type="submit">
            <Upload size={18} aria-hidden="true" />
            {isUploading ? "Reading..." : "Read receipt"}
          </button>
        </form>
      ) : null}

      {error ? <p className="error">{error}</p> : null}

      {preview ? (
        <section className="panel stack">
          <header>
            <h2>
              <ReceiptText size={20} aria-hidden="true" /> Check your receipt
            </h2>
          </header>

          <div className="review-grid">
            <label>
              Store name
              <input
                value={storeName}
                onChange={(event) => setStoreName(event.target.value)}
              />
            </label>
            <label>
              Purchase date
              <input
                type="date"
                value={purchasedAt}
                onChange={(event) => setPurchasedAt(event.target.value)}
              />
            </label>
            <label>
              Store location
              <input
                value={storeLocation}
                onChange={(event) => setStoreLocation(event.target.value)}
              />
            </label>
          </div>

          {preview.parsed.purchased_at_needs_review ? (
            <p className="warning-note">
              Please check the purchase date: it looks misread (in the future, more than 18 months
              ago, or unreadable on the receipt).
            </p>
          ) : null}

          {preview.parsed.subtotal_mismatch ? (
            <p className="warning-note">
              These lines don&rsquo;t add up to the printed subtotal
              {preview.parsed.subtotal !== null ? ` (${formatMoney(preview.parsed.subtotal)})` : ""}, so a price
              may be misread. Compare the prices with your receipt before saving.
            </p>
          ) : null}

          <div className="line-list">
            {items.map((item, index) => (
              <ReceiptLineEditor
                key={`${item.source_line ?? "manual"}-${index}`}
                line={item}
                onChange={(patch) => updateItem(index, patch)}
                onRemove={() => removeItem(index)}
              />
            ))}
          </div>

          <div className="actions">
            <button className="secondary" type="button" onClick={addItem}>
              <Plus size={18} aria-hidden="true" />
              Add item
            </button>
            <button disabled={isSaving || !storeName || items.length === 0} type="button" onClick={handleSave}>
              <Save size={18} aria-hidden="true" />
              {isSaving ? "Saving..." : "Save receipt"}
            </button>
          </div>

          {savedReceipt ? (
            <p className="save-status">
              Receipt saved with {savedReceipt.items.length} item
              {savedReceipt.items.length === 1 ? "" : "s"} totaling{" "}
              {formatMoney(savedReceipt.items.reduce((sum, item) => sum + item.price, 0))}.
            </p>
          ) : null}

          <h3>Text we found</h3>
          <pre className="ocr-text">{preview.extracted_text}</pre>
        </section>
      ) : null}
    </div>
  );
}
