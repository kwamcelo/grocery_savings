"""Record/replay for the two external services, at their app boundaries.

- Gemini extraction (`extract_receipt_from_image`): one JSON file per corpus receipt in
  tests/recordings/gemini/, holding Gemini's raw text response. Replay looks the upload up
  by the sha256 of the file bytes and fails if the prompt has changed since recording
  (prompt sha256 is stored), so a changed receipt file or prompt is detected, never
  silently replayed.
- Google geocoding (`geocode_address`): tests/recordings/geocoding.json maps each query
  string to the raw Geocoding API payload.

Replay needs no network and no API keys; it runs the app's own parsing on the recorded
raw responses. A missing recording raises `MissingRecording` with the record command.

Record (hits the real APIs; needs GEMINI_API_KEY and GOOGLE_MAPS_API_KEY), from backend/:

    python -m tests.recordings --record                 # every receipt + geocode query
    python -m tests.recordings --record IMG_4254        # only these receipts
    python -m tests.recordings --record --geocoding-only # geocoding only (no Gemini cost)
    python -m tests.recordings --check                  # offline: are recordings fresh?

Keys come from the environment or backend/.env; `--env-file PATH` loads another .env.
"""

import argparse
import hashlib
import json
import os
import sys
import time
from datetime import datetime, timezone
from pathlib import Path

from app.services import geocoding, ocr
from app.services.parser import ParsedReceipt

from tests.corpus import CorpusReceipt, corpus_receipts, expected_geocode_queries


RECORDINGS_DIR = Path(__file__).resolve().parent / "recordings"
GEMINI_DIR = RECORDINGS_DIR / "gemini"
GEOCODING_FILE = RECORDINGS_DIR / "geocoding.json"
RECORD_COMMAND = "python -m tests.recordings --record"


class MissingRecording(RuntimeError):
    pass


def prompt_sha256() -> str:
    return hashlib.sha256(ocr.GEMINI_RECEIPT_PROMPT.encode()).hexdigest()


def normalize_query(query: str) -> str:
    return " ".join(query.split())


# ---------------------------------------------------------------- replay


def load_gemini_recordings() -> dict[str, dict]:
    """Recordings keyed by sha256 of the receipt file bytes."""
    recordings = {}
    for path in sorted(GEMINI_DIR.glob("*.json")):
        recording = json.loads(path.read_text())
        recordings[recording["file_sha256"]] = recording
    return recordings


def load_geocoding_recordings() -> dict[str, dict]:
    if not GEOCODING_FILE.exists():
        return {}
    return json.loads(GEOCODING_FILE.read_text())


def replay_extract_receipt_from_image(
    image_bytes: bytes,
    mime_type: str | None = None,
) -> tuple[str, ParsedReceipt]:
    file_sha = hashlib.sha256(image_bytes).hexdigest()
    recording = load_gemini_recordings().get(file_sha)
    if recording is None:
        raise MissingRecording(
            f"No Gemini recording for an upload with sha256 {file_sha[:12]}. "
            f"Add the receipt to test_receipts/ and run `{RECORD_COMMAND}`."
        )
    if recording["prompt_sha256"] != prompt_sha256():
        raise MissingRecording(
            f"Gemini recording for {recording['receipt']} was made with a different prompt. "
            f"Re-record with `{RECORD_COMMAND} {recording['receipt']}`."
        )
    return ocr.receipt_from_gemini_response(recording["response_text"])


def replay_geocode_payload(address: str, api_key: str = "") -> dict:
    """Replay for `request_geocode_payload` (the HTTP boundary): the raw recorded payload."""
    query = normalize_query(address)
    recordings = load_geocoding_recordings()
    if query not in recordings:
        raise MissingRecording(
            f"No geocoding recording for {query!r}. Run `{RECORD_COMMAND}` "
            "(queries come from tests/corpus.py and the recorded Gemini extractions)."
        )
    return recordings[query]


def replay_geocode_address(address: str) -> geocoding.GeocodeResult | None:
    if not address.strip():
        return None
    return geocoding.geocode_result_from_payload(replay_geocode_payload(address))


# ---------------------------------------------------------------- freshness


def gemini_recording_path(receipt: CorpusReceipt) -> Path:
    return GEMINI_DIR / f"{receipt.name}.json"


def stale_gemini_recordings() -> list[str]:
    problems = []
    for receipt in corpus_receipts():
        path = gemini_recording_path(receipt)
        if not path.exists():
            problems.append(f"{receipt.name}: no Gemini recording")
            continue
        recording = json.loads(path.read_text())
        if recording["file_sha256"] != receipt.sha256:
            problems.append(f"{receipt.name}: receipt file changed since recording")
        if recording["prompt_sha256"] != prompt_sha256():
            problems.append(f"{receipt.name}: prompt changed since recording")
    return problems


def receipt_geocode_queries(receipt: CorpusReceipt) -> list[str]:
    """Expected-store queries plus the query the app makes for the recorded extraction."""
    queries = list(expected_geocode_queries(receipt))
    path = gemini_recording_path(receipt)
    if path.exists():
        _, parsed = ocr.receipt_from_gemini_response(json.loads(path.read_text())["response_text"])
        query = geocoding.store_geocode_query(parsed.store_name, parsed.store_location_text)
        if query:
            queries.append(query)
    return [normalize_query(query) for query in queries]


def required_geocode_queries() -> list[str]:
    queries: list[str] = []
    for receipt in corpus_receipts():
        queries.extend(q for q in receipt_geocode_queries(receipt) if q not in queries)
    return queries


def missing_geocode_queries() -> list[str]:
    recorded = load_geocoding_recordings()
    return [query for query in required_geocode_queries() if query not in recorded]


# ---------------------------------------------------------------- record


TRANSIENT_ERRORS = ("503", "UNAVAILABLE", "RESOURCE_EXHAUSTED", "timed out")


def call_with_retry(fn, *args, attempts: int = 5):
    """Retry transient API failures (overloaded model, rate limits) with backoff."""
    for attempt in range(1, attempts + 1):
        try:
            return fn(*args)
        except RuntimeError as exc:
            if attempt == attempts or not any(marker in str(exc) for marker in TRANSIENT_ERRORS):
                raise
            delay = 10 * attempt
            print(f"  transient error, retrying in {delay}s ({attempt}/{attempts - 1})")
            time.sleep(delay)


def record_gemini(receipt: CorpusReceipt) -> None:
    response_text = call_with_retry(
        ocr.request_gemini_receipt_json, receipt.file_bytes, receipt.mime_type
    )
    ocr.receipt_from_gemini_response(response_text)  # fail now if it can't be parsed
    recording = {
        "receipt": receipt.name,
        "file": receipt.path.name,
        "file_sha256": receipt.sha256,
        "prompt_sha256": prompt_sha256(),
        "model": ocr.gemini_model_name(),
        "recorded_at": datetime.now(timezone.utc).isoformat(timespec="seconds"),
        "response_text": response_text,
    }
    GEMINI_DIR.mkdir(parents=True, exist_ok=True)
    gemini_recording_path(receipt).write_text(json.dumps(recording, indent=2, ensure_ascii=False) + "\n")


# Real answers worth replaying; anything else (REQUEST_DENIED, OVER_QUERY_LIMIT, ...) is
# an account/request problem and is never written as a recording.
RECORDABLE_GEOCODE_STATUSES = {"OK", "ZERO_RESULTS"}


def record_geocoding(queries: list[str]) -> bool:
    """Record each query; returns False if any query got an unrecordable answer."""
    api_key = os.getenv("GOOGLE_MAPS_API_KEY", "").strip()
    recordings = load_geocoding_recordings()
    all_recorded = True
    for query in queries:
        payload = geocoding.request_geocode_payload(query, api_key)
        status = payload.get("status")
        if status in RECORDABLE_GEOCODE_STATUSES:
            recordings[query] = payload
            print(f"  geocoded {query!r}: {status}")
        else:
            all_recorded = False
            print(f"  NOT recorded {query!r}: {status} {payload.get('error_message', '')}".rstrip())
    if recordings:
        RECORDINGS_DIR.mkdir(parents=True, exist_ok=True)
        GEOCODING_FILE.write_text(
            json.dumps(dict(sorted(recordings.items())), indent=2, ensure_ascii=False) + "\n"
        )
    return all_recorded


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    mode = parser.add_mutually_exclusive_group(required=True)
    mode.add_argument("--record", action="store_true", help="call the real APIs and rewrite recordings")
    mode.add_argument("--check", action="store_true", help="report missing/stale recordings (offline)")
    parser.add_argument("receipts", nargs="*", help="receipt names to record (default: all)")
    parser.add_argument(
        "--env-file",
        type=Path,
        help="load API keys from this .env file (backend/.env is already loaded by the app)",
    )
    parser.add_argument(
        "--geocoding-only",
        action="store_true",
        help="skip Gemini; record only geocoding queries (no Gemini cost)",
    )
    args = parser.parse_args(argv)

    if args.env_file:
        from dotenv import load_dotenv

        load_dotenv(args.env_file, override=True)

    if args.check:
        problems = stale_gemini_recordings() + [
            f"geocoding: no recording for {query!r}" for query in missing_geocode_queries()
        ]
        for problem in problems:
            print(problem)
        print("recordings are up to date" if not problems else f"{len(problems)} problem(s)")
        return 1 if problems else 0

    needed = ["GOOGLE_MAPS_API_KEY"] + ([] if args.geocoding_only else ["GEMINI_API_KEY"])
    for name in needed:
        if not os.getenv(name, "").strip():
            print(f"{name} is not set; recording needs real API keys.", file=sys.stderr)
            return 2

    receipts = corpus_receipts()
    if args.receipts:
        unknown = set(args.receipts) - {receipt.name for receipt in receipts}
        if unknown:
            print(f"unknown receipts: {sorted(unknown)}", file=sys.stderr)
            return 2
        receipts = [receipt for receipt in receipts if receipt.name in args.receipts]

    if not args.geocoding_only:
        for receipt in receipts:
            print(f"recording Gemini extraction for {receipt.name} ...")
            record_gemini(receipt)

    queries = required_geocode_queries()
    if args.receipts:
        # Re-record only the chosen receipts' queries (plus anything missing); keep the rest.
        recorded = load_geocoding_recordings()
        wanted = {query for receipt in receipts for query in receipt_geocode_queries(receipt)}
        queries = [query for query in queries if query in wanted or query not in recorded]
    print(f"recording {len(queries)} geocoding queries ...")
    if not record_geocoding(queries):
        print("Some geocoding queries were not recorded (see above).", file=sys.stderr)
        return 1
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
