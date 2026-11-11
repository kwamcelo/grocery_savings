"""The real receipt corpus in backend/test_receipts/.

Every receipt is an image/PDF plus `<name>_expected.json` written by the developer.
Adding a receipt = drop both files in, then run the record command (see tests/recordings.py).
"""

import hashlib
import json
import re
from dataclasses import dataclass
from functools import cached_property
from pathlib import Path


BACKEND_DIR = Path(__file__).resolve().parents[1]
RECEIPT_DIR = BACKEND_DIR / "test_receipts"

MIME_TYPES = {
    ".jpg": "image/jpeg",
    ".jpeg": "image/jpeg",
    ".png": "image/png",
    ".webp": "image/webp",
    ".heic": "image/heic",
    ".tif": "image/tiff",
    ".tiff": "image/tiff",
    ".pdf": "application/pdf",
}


@dataclass(frozen=True)
class CorpusReceipt:
    name: str
    path: Path
    expected_path: Path

    @property
    def mime_type(self) -> str:
        return MIME_TYPES[self.path.suffix.lower()]

    @cached_property
    def file_bytes(self) -> bytes:
        return self.path.read_bytes()

    @cached_property
    def sha256(self) -> str:
        return hashlib.sha256(self.file_bytes).hexdigest()

    @cached_property
    def expected(self) -> dict:
        return json.loads(self.expected_path.read_text())


def corpus_receipts() -> list[CorpusReceipt]:
    receipts = []
    for path in sorted(RECEIPT_DIR.iterdir()):
        if path.suffix.lower() not in MIME_TYPES:
            continue
        expected_path = path.with_name(f"{path.stem}_expected.json")
        if not expected_path.exists():
            raise FileNotFoundError(f"{path.name} has no {expected_path.name}")
        receipts.append(CorpusReceipt(name=path.stem, path=path, expected_path=expected_path))
    return receipts


def city_from_address(address: str) -> str | None:
    """'5945 Berton Ave, Vancouver, BC V6S 0B3' -> 'Vancouver, BC'."""
    match = re.search(r",\s*([^,]+),\s*([A-Z]{2})\b", address)
    if not match:
        return None
    return f"{match.group(1).strip()}, {match.group(2)}"


def expected_geocode_queries(receipt: CorpusReceipt) -> list[str]:
    """Geocoding queries a test may need for this receipt's expected store.

    - the printed address on its own, and as "<store name>, <address>" (today's app query);
    - for receipts with no printed address, a store-name lookup such as
      "Save-On-Foods UBC, Vancouver, BC", plus the expected (looked-up) address itself.
    """
    from app.services.geocoding import store_geocode_query

    expected = receipt.expected
    store_name = expected.get("store_name") or ""
    location = expected.get("store_location_text")
    store = expected.get("store") or {}
    queries = []
    if location:
        queries.append(location)
        queries.append(store_geocode_query(store_name, location))
    else:
        city = city_from_address(store.get("address") or "")
        queries.append(f"{store_name}, {city}" if city else store_name)
    if store.get("address"):
        queries.append(store["address"])
    return [query for query in queries if query]
