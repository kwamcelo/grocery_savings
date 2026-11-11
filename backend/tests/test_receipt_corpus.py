"""The real receipt corpus (test_receipts/) through the HTTP API.

Replay tier (default `pytest`): Gemini and geocoding answers come from tests/recordings/.
Golden tier (`pytest -m golden`): the same uploads against the real APIs, compared with
each `_expected.json` using the tolerances in tests/golden_compare.py.
"""

import os

import pytest
from fastapi.testclient import TestClient

import app.main as main
from app.services.geocoding import store_geocode_query

from tests import recordings
from tests.corpus import CorpusReceipt, corpus_receipts
from tests.golden_compare import compare_receipt


RECEIPTS = corpus_receipts()


def upload(client: TestClient, receipt: CorpusReceipt) -> dict:
    response = client.post(
        "/receipts/upload",
        files={"file": (receipt.path.name, receipt.file_bytes, receipt.mime_type)},
    )
    assert response.status_code == 200, response.text
    return response.json()["parsed"]


def geocode_extracted_store(parsed: dict) -> tuple[str | None, tuple[float, float] | None]:
    """Geocode the extracted store the way the app does after saving a receipt.
    Returns (query, coordinates); query is None when the app has nothing to geocode."""
    query = store_geocode_query(parsed["store_name"], parsed["store_location_text"])
    result = main.geocode_address(query) if query else None
    return query, ((result.latitude, result.longitude) if result else None)


def test_corpus_has_ten_receipts() -> None:
    assert len(RECEIPTS) >= 10


def skip_unless_geocoding_recorded() -> None:
    # Geocoding recordings could not be made yet (Google Maps project billing is disabled,
    # every request returns REQUEST_DENIED). Once tests/recordings/geocoding.json is
    # committed, these tests run and any missing query fails.
    if not recordings.GEOCODING_FILE.exists():
        pytest.skip(
            "no geocoding recordings committed yet; run "
            f"`{recordings.RECORD_COMMAND} --geocoding-only` with a working GOOGLE_MAPS_API_KEY"
        )


def test_gemini_recordings_cover_the_corpus_and_are_fresh() -> None:
    assert recordings.stale_gemini_recordings() == [], (
        f"Re-record with `{recordings.RECORD_COMMAND}`"
    )


def test_geocoding_recordings_cover_the_corpus() -> None:
    skip_unless_geocoding_recorded()
    assert recordings.missing_geocode_queries() == [], (
        f"Re-record with `{recordings.RECORD_COMMAND} --geocoding-only`"
    )


@pytest.mark.parametrize("receipt", RECEIPTS, ids=lambda receipt: receipt.name)
def test_replayed_receipt_uploads(client: TestClient, receipt: CorpusReceipt) -> None:
    parsed = upload(client, receipt)

    assert parsed["store_name"]
    assert parsed["items"]


@pytest.mark.parametrize("receipt", RECEIPTS, ids=lambda receipt: receipt.name)
def test_replayed_store_geocodes(client: TestClient, receipt: CorpusReceipt) -> None:
    skip_unless_geocoding_recorded()
    parsed = upload(client, receipt)

    geocode_extracted_store(parsed)  # replays without network; raises if unrecorded


@pytest.mark.parametrize("receipt", RECEIPTS, ids=lambda receipt: receipt.name)
def test_golden_comparison_accepts_the_expected_receipt_itself(receipt: CorpusReceipt) -> None:
    expected = receipt.expected
    store = expected["store"]
    parsed = {
        "store_name": expected["store_name"],
        "store_location_text": expected["store_location_text"],
        "purchased_at": expected["purchased_at"],
        "items": [{**item, "line": item["source_line"]} for item in expected["items"]],
    }

    comparison = compare_receipt(
        receipt.name, expected, parsed, "expected store", (store["latitude"], store["longitude"])
    )

    assert comparison.mismatches == [], comparison.report()


def golden_keys_missing() -> list[str]:
    return [name for name in ("GEMINI_API_KEY", "GOOGLE_MAPS_API_KEY") if not os.getenv(name, "").strip()]


@pytest.mark.golden
@pytest.mark.parametrize("receipt", RECEIPTS, ids=lambda receipt: receipt.name)
def test_golden_real_extraction_matches_expected(client: TestClient, receipt: CorpusReceipt) -> None:
    missing = golden_keys_missing()
    if missing:
        pytest.skip(f"golden tier needs {', '.join(missing)}")

    response = client.post(
        "/receipts/upload",
        files={"file": (receipt.path.name, receipt.file_bytes, receipt.mime_type)},
    )
    if response.status_code != 200:
        write_golden_report(f"{receipt.name}: upload failed ({response.status_code}): {response.text}")
        pytest.fail(f"upload failed: {response.text}")
    parsed = response.json()["parsed"]
    comparison = compare_receipt(
        receipt.name, receipt.expected, parsed, *geocode_extracted_store(parsed)
    )

    write_golden_report(comparison.report())
    assert comparison.mismatches == [], comparison.report()


def write_golden_report(text: str) -> None:
    """Append to $GOLDEN_REPORT when set (the golden workflow shows it in the job summary)."""
    report_path = os.getenv("GOLDEN_REPORT")
    if report_path:
        with open(report_path, "a") as report:
            report.write(text + "\n")
