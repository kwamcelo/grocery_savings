"use client";

import { MapPin } from "lucide-react";
import { StoreLookup } from "@/lib/api";

/** What saving sends when the user rejects the found location: chain name only (#5). */
export const NO_STORE_LOOKUP: StoreLookup = {
  address: null,
  latitude: null,
  longitude: null,
  source: "none",
};

export function hasFoundLocation(lookup: StoreLookup | null): lookup is StoreLookup {
  return Boolean(lookup && lookup.source !== "none" && lookup.latitude !== null && lookup.longitude !== null);
}

/** The store lookup to send on save: the found one if confirmed, else none. */
export function confirmedStoreLookup(lookup: StoreLookup | null, confirmed: boolean): StoreLookup | null {
  if (!hasFoundLocation(lookup)) return lookup;
  return confirmed ? lookup : NO_STORE_LOOKUP;
}

type Props = {
  chain: string | null;
  branch: string | null;
  lookup: StoreLookup | null;
  confirmed: boolean;
  onConfirmedChange: (confirmed: boolean) => void;
};

/** The store's chain/branch and the location found for it, for the user to confirm (#5). */
export default function StoreLookupConfirm({ chain, branch, lookup, confirmed, onConfirmedChange }: Props) {
  const storeLabel = [chain, branch].filter(Boolean).join(" · ");

  return (
    <div className="store-lookup" role="group" aria-label="Store location">
      <MapPin size={18} aria-hidden="true" />
      <div className="stack">
        {storeLabel ? <strong>{storeLabel}</strong> : null}
        {hasFoundLocation(lookup) ? (
          <>
            <span>
              {lookup.source === "name" ? "Found by store name: " : "Found at: "}
              {lookup.address ?? `${lookup.latitude}, ${lookup.longitude}`}
            </span>
            <label className="checkbox-label">
              <input
                type="checkbox"
                checked={confirmed}
                onChange={(event) => onConfirmedChange(event.target.checked)}
              />
              This is the right store location
            </label>
          </>
        ) : (
          <span className="muted">Location not found; the store is saved by chain name only.</span>
        )}
      </div>
    </div>
  );
}
