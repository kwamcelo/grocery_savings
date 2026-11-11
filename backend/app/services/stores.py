"""Stores as chain + branch (#5).

- Chain: a known chain recognised in the printed store name ("SIMON'S NF VANCOUVER ALMA"
  is a No Frills franchise), otherwise the store name itself (an independent store is a
  chain of one).
- Lookup: where the store is. A printed address is geocoded (source "address"); with no
  printed address the store is looked up by name, e.g. "Save-On-Foods, UBC" (source
  "name"). The upload page shows the result for the user to confirm; if neither works
  the store is saved with its chain name only.
- Branch identity: chain + location. Two of the user's stores of the same chain within
  BRANCH_RADIUS_KM are the same branch, however the address was written.
"""

import logging
import re
from datetime import datetime

import httpx
from sqlalchemy import select
from sqlalchemy.engine import Connection, Engine
from sqlalchemy.orm import Session

from ..models import Store
from ..schemas import StoreLookup
from . import geocoding


logger = logging.getLogger(__name__)

BRANCH_RADIUS_KM = 0.1
UNKNOWN_STORE = "Unknown Store"

# Canonical chain name -> how it appears on receipts (matched case-insensitively against
# the printed store name). Franchise receipts print the franchisee first and the chain as
# an abbreviation ("SIMON'S NF VANCOUVER ALMA").
_SEP = r"[\W_]*"
KNOWN_CHAINS: list[tuple[str, str]] = [
    ("No Frills", rf"\bno{_SEP}frills\b|\bnf\b"),
    ("Save-On-Foods", rf"\bsave{_SEP}on(?:{_SEP}foods)?\b"),
    ("Real Canadian Superstore", rf"\b(?:real{_SEP}canadian{_SEP})?superstore\b|\brcss\b"),
    ("T&T Supermarket", rf"\bt{_SEP}&?{_SEP}t{_SEP}supermarket\b|\bt&t\b"),
    ("Whole Foods Market", rf"\bwhole{_SEP}foods\b(?:{_SEP}market\b)?"),
    ("Thrifty Foods", rf"\bthrifty{_SEP}foods\b"),
    ("Fresh St. Market", rf"\bfresh{_SEP}st(?:reet)?{_SEP}market\b"),
    ("Choices Markets", rf"\bchoices{_SEP}markets?\b"),
    ("Nesters Market", rf"\bnesters\b(?:{_SEP}market\b)?"),
    ("Urban Fare", rf"\burban{_SEP}fare\b"),
    ("Shoppers Drug Mart", rf"\bshoppers{_SEP}drug{_SEP}mart\b"),
    ("London Drugs", rf"\blondon{_SEP}drugs\b"),
    ("Safeway", r"\bsafeway\b"),
    ("FreshCo", rf"\bfresh{_SEP}co\b"),
    ("Walmart", rf"\bwal{_SEP}mart\b"),
    ("Costco", r"\bcostco\b"),
    ("Loblaws", r"\bloblaws\b"),
    ("Sobeys", r"\bsobeys\b"),
    ("IGA", r"\biga\b"),
    ("H Mart", rf"\bh{_SEP}mart\b"),
]


def clean(text: str | None) -> str:
    return " ".join((text or "").split())


def chain_key(text: str | None) -> str:
    """Case/space/punctuation-insensitive chain identity: "Kim's MART" == "Kim's Mart"."""
    return re.sub(r"[^a-z0-9]+", "", (text or "").lower())


def looks_like_address(text: str | None) -> bool:
    """A printed address has a street number; "UBC" is a branch name, not an address."""
    return bool(re.search(r"\d", text or ""))


def tidy_case(text: str) -> str:
    """ALL-CAPS receipt text in title case, keeping short acronyms: "VANCOUVER ALMA" ->
    "Vancouver Alma", "UBC" -> "UBC". Mixed-case text is left alone."""
    if text != text.upper():
        return text
    return " ".join(
        word if len(word) <= 3 and word.isalpha() else word[:1] + word[1:].lower()
        for word in text.split()
    )


def known_chain(text: str | None) -> tuple[str, str | None] | None:
    """(canonical chain, branch hint printed after it) when `text` names a known chain."""
    text = clean(text)
    for chain, pattern in KNOWN_CHAINS:
        match = re.search(pattern, text, re.IGNORECASE)
        if match:
            rest = text[match.end():].strip(" -,#:/")
            return chain, (tidy_case(rest) if re.search(r"[A-Za-z]", rest) else None)
    return None


def resolve_chain(
    store_name: str | None,
    chain: str | None = None,
    location_text: str | None = None,
) -> tuple[str, str | None]:
    """(chain, branch) for a store. A given `chain` wins, canonicalised if it is a known
    chain; otherwise a known chain in the name; otherwise the name (a chain of one)."""
    name = clean(store_name) or UNKNOWN_STORE
    given = clean(chain)
    found = known_chain(given) if given else None
    from_name = known_chain(name)
    if found:
        resolved, branch = found[0], found[1] or (from_name[1] if from_name and from_name[0] == found[0] else None)
    elif given:
        resolved, branch = given, None
    elif from_name:
        resolved, branch = from_name
    else:
        resolved, branch = tidy_case(re.sub(r"\s*#\s*\d+$", "", name)) or name, None
    if not branch and known_chain(resolved) and location_text and not looks_like_address(location_text):
        branch = tidy_case(clean(location_text))
    return resolved, branch


# ---------------------------------------------------------------- lookup


def lookup_query(store_name: str | None, location_text: str | None) -> str | None:
    """The one geocoding query for a store, or None when it can't be looked up.

    "<name>, <printed location>" — an address ("address" lookup) or a branch name such as
    "UBC" ("name" lookup). With no printed location, the name alone only when it is a
    known chain with a branch in it ("Save-On-Foods UBC"): a bare chain name would find an
    arbitrary branch, and a bare independent name an arbitrary place.
    """
    name = clean(store_name)
    location = clean(location_text)
    if not name or name == UNKNOWN_STORE:
        return location or None
    if location:
        return f"{name}, {location}"
    found = known_chain(name)
    return name if found and found[1] else None


def lookup_source(location_text: str | None) -> str:
    return "address" if looks_like_address(location_text) else "name"


def lookup_store(store_name: str | None, location_text: str | None) -> StoreLookup | None:
    """Geocode the store (see `lookup_query`); None when nothing is found."""
    query = lookup_query(store_name, location_text)
    if not query:
        return None
    try:
        result = geocoding.geocode_address(query)
    except httpx.HTTPError:
        # Geocoding is best effort: the store is still saved with its chain name.
        logger.warning("store lookup failed", exc_info=True)
        return None
    if not result:
        return None
    return StoreLookup(
        address=result.address,
        latitude=result.latitude,
        longitude=result.longitude,
        source=lookup_source(location_text),
    )


def store_preview(store_name: str | None, location_text: str | None, chain: str | None = None) -> dict:
    """Store fields for the upload preview: chain, branch and the lookup to confirm."""
    resolved, branch = resolve_chain(store_name, chain, location_text)
    return {
        "store_chain": resolved,
        "store_branch": branch,
        "store_lookup": lookup_store(store_name, location_text),
    }


# ---------------------------------------------------------------- branch matching


def has_location(lookup: StoreLookup | None) -> bool:
    return bool(lookup and lookup.latitude is not None and lookup.longitude is not None)


def find_branch(
    candidates: list[Store],
    location_text: str | None,
    lookup: StoreLookup | None,
) -> Store | None:
    """The candidate (same user, same chain) that is this branch, if any."""
    location = chain_key(location_text)
    same_text = [store for store in candidates if location and chain_key(store.location_text) == location]
    if has_location(lookup):
        located = sorted(
            (
                (geocoding.distance_km(lookup.latitude, lookup.longitude, store.latitude, store.longitude), store.id, store)
                for store in candidates
                if store.latitude is not None and store.longitude is not None
            ),
            key=lambda entry: entry[:2],
        )
        if located and located[0][0] <= BRANCH_RADIUS_KM:
            return located[0][2]
        return next((store for store in same_text if store.latitude is None), None)
    if same_text:
        return same_text[0]
    if not location:
        # Chain name only: the chain's "unknown branch".
        return next(
            (store for store in candidates if store.latitude is None and not store.location_text),
            None,
        )
    return None


def find_or_create_branch(
    db: Session,
    store_name: str,
    user_id: str | None,
    location_text: str | None = None,
    chain: str | None = None,
    branch: str | None = None,
    lookup: StoreLookup | None = None,
) -> Store:
    """The user's store (branch) for a receipt, created if new."""
    name = clean(store_name) or UNKNOWN_STORE
    location_text = clean(location_text) or None
    resolved_chain, resolved_branch = resolve_chain(name, chain, location_text)
    branch = clean(branch) or resolved_branch

    key = chain_key(resolved_chain)
    candidates = [
        store
        for store in db.scalars(select(Store).where(Store.user_id == user_id).order_by(Store.id))
        if chain_key(store.chain or store.name) == key
    ]
    store = find_branch(candidates, location_text, lookup)
    if not store:
        store = Store(name=name, user_id=user_id, chain=resolved_chain, branch=branch)
        db.add(store)
    if not store.chain:
        store.chain = resolved_chain
    if branch and not store.branch:
        store.branch = branch
    if location_text and not store.location_text:
        store.location_text = location_text
    if has_location(lookup) and store.latitude is None:
        store.latitude = lookup.latitude
        store.longitude = lookup.longitude
        store.address = lookup.address
        store.location_source = lookup.source
        store.geocoded_at = datetime.utcnow()
    db.flush()
    return store


# ---------------------------------------------------------------- background geocoding


def geocode_store_by_id(store_id: int, bind: Engine | Connection) -> None:
    """Look up a saved store that has no location yet (a background task after save).

    `bind` is the request session's engine/connection, so the task uses the same
    database as the request that created the store.
    """
    with Session(bind=bind) as db:
        store = db.get(Store, store_id)
        if not store or (store.latitude is not None and store.longitude is not None):
            return
        found = lookup_store(store.name, store.location_text)
        if not found:
            return
        store.latitude = found.latitude
        store.longitude = found.longitude
        store.address = found.address
        store.location_source = found.source
        store.geocoded_at = datetime.utcnow()
        db.commit()
