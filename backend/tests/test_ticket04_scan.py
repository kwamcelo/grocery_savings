"""#4 Scan -> grouped items. Locked acceptance tests.

Replay tier: each corpus receipt is uploaded through the API with Gemini replayed from
tests/recordings/gemini/. When #4 changes the prompt it re-records
(`python -m tests.recordings --record`); these tests assert the developer's
`_expected.json`, never what an older prompt happened to return.

Expected-failure ids live in tests/expected_failures.txt (see CLAUDE.md).
"""

import re
from datetime import date

import pytest
from fastapi.testclient import TestClient

from tests.acceptance_support import (
    RECEIPTS,
    close,
    expected,
    is_organic,
    norm,
    pair_items,
    parsed_line_for,
    populate_catalog,
    save_preview,
    upload,
)


pytestmark = pytest.mark.ticket(4)

NAMES = sorted(RECEIPTS)
KIMS_MART = ["IMG_4254", "IMG_4255"]
EXCLUDED_LINE = re.compile(
    r"\bdeposit\b|recycl|\benv(ironment(al)?)?\.?\s*fee|\bbag fee\b|\bredeem|\bpoints?\b",
    re.IGNORECASE,
)


def paired(client: TestClient, name: str) -> tuple[dict, list[tuple[dict, dict]]]:
    preview = upload(client, name)
    pairs, missing, unexpected = pair_items(expected(name)["items"], preview["parsed"]["items"])
    assert not missing, f"lines not extracted: {[item['name'] for item in missing]}"
    assert not unexpected, f"lines that aren't items: {[item['name'] for item in unexpected]}"
    return preview, pairs


@pytest.mark.parametrize("name", NAMES)
def test_every_line_gets_the_expected_group(client: TestClient, name: str) -> None:
    _, pairs = paired(client, name)

    wrong = [
        (exp["name"], exp["group"], act.get("group"))
        for exp, act in pairs
        if norm(act.get("group")) != norm(exp["group"])
    ]
    assert wrong == [], "(line, expected group, extracted group)"


@pytest.mark.parametrize("name", NAMES)
def test_items_and_prices_match_the_receipt(client: TestClient, name: str) -> None:
    """Every item has a non-zero price from its own line; codes/SKUs aren't items. A wrong
    price is only tolerated when the receipt is flagged because its lines don't add up to
    the printed subtotal."""
    preview, pairs = paired(client, name)

    assert all(act["price"] > 0 for _, act in pairs), [act for _, act in pairs if act["price"] <= 0]
    wrong_prices = [
        (exp["name"], exp["price"], act["price"]) for exp, act in pairs if not close(exp["price"], act["price"])
    ]
    if wrong_prices:
        assert preview["parsed"]["subtotal_mismatch"] is True, wrong_prices


@pytest.mark.parametrize("name", NAMES)
def test_deposits_fees_bags_and_points_are_not_items(client: TestClient, name: str) -> None:
    items = upload(client, name)["parsed"]["items"]

    assert [i["name"] for i in items if EXCLUDED_LINE.search(f"{i['name']} {i.get('line')}")] == []
    excluded_amounts = [line["amount"] for line in expected(name)["excluded_lines"] if line["amount"] < 0]
    assert not [i for i in items if any(close(i["price"], amount) for amount in excluded_amounts)]


@pytest.mark.parametrize("name", NAMES)
def test_purchase_date_is_right_or_flagged_for_confirmation(client: TestClient, name: str) -> None:
    parsed = upload(client, name)["parsed"]
    exp = expected(name)

    if parsed["purchased_at"] == exp["purchased_at"]:
        return
    if parsed["purchased_at"] is None and any("tolerate null" in n.lower() for n in exp.get("notes", [])):
        return
    assert parsed["purchased_at_needs_review"] is True, (
        f"date {parsed['purchased_at']} (expected {exp['purchased_at']}) is not flagged"
    )


@pytest.mark.parametrize("name", NAMES)
def test_implausible_purchase_dates_are_flagged(client: TestClient, name: str) -> None:
    """In the future, or older than ~18 months: ask the user to confirm."""
    parsed = upload(client, name)["parsed"]
    if parsed["purchased_at"] is None:
        return
    purchased = date.fromisoformat(parsed["purchased_at"])
    age_days = (date.today() - purchased).days
    if age_days < 0 or age_days > 18 * 31:
        assert parsed["purchased_at_needs_review"] is True


def test_kims_mart_date_is_read_month_first(client: TestClient) -> None:
    """Printed 06/03/26; Kim's Mart prints MM/DD/YY."""
    assert upload(client, "IMG_4254")["parsed"]["purchased_at"] == "2026-06-03"


def test_ginger_ale_is_grouped_as_ginger_ale_never_ginger(client: TestClient) -> None:
    items = upload(client, "IMG_4255")["parsed"]["items"]

    ginger_ale = parsed_line_for(items, r"ginger\s*ale")
    assert norm(ginger_ale["group"]) == "ginger ale"
    assert norm(ginger_ale["brand"]) == "canada dry"
    ginger = parsed_line_for(items, r"^ginger\b(?!\s*ale)")
    assert norm(ginger["group"]) == "ginger"


def test_sizes_are_captured_as_attributes(client: TestClient) -> None:
    ginger_ale = parsed_line_for(upload(client, "IMG_4255")["parsed"]["items"], r"ginger\s*ale")

    attributes = ginger_ale["attributes"]
    assert float(attributes.get("size")) == 355
    assert norm(str(attributes.get("size_unit"))) == "ml"


@pytest.mark.parametrize("name", NAMES)
def test_organic_attribute_matches_the_receipt(client: TestClient, name: str) -> None:
    _, pairs = paired(client, name)

    wrong = [exp["name"] for exp, act in pairs if is_organic(act.get("attributes")) != is_organic(exp["attributes"])]
    assert wrong == []


@pytest.mark.parametrize("name", NAMES)
def test_deal_lines_carry_paid_price_regular_price_and_deal_text(client: TestClient, name: str) -> None:
    _, pairs = paired(client, name)

    for exp, act in pairs:
        if exp["deal"]:
            assert act.get("deal"), f"{exp['name']}: deal {exp['deal']!r} not extracted"
            assert close(act["price"], exp["price"]), f"{exp['name']}: paid {act['price']}"
            assert close(act.get("regular_price"), exp["regular_price"]), (
                f"{exp['name']}: regular {act.get('regular_price')}, expected {exp['regular_price']}"
            )
        else:
            assert not act.get("deal"), f"{exp['name']}: unexpected deal {act.get('deal')!r}"
            assert act.get("regular_price") is None or close(act["regular_price"], act["price"])


@pytest.mark.parametrize("name", NAMES)
def test_only_uncertain_lines_are_flagged(client: TestClient, act_as, name: str) -> None:
    """With the shared catalog already knowing the corpus groups, only the lines the
    developer marked needs_review are flagged (Kim's Mart MEAT lines carry no cut or
    weight)."""
    populate_catalog(client, act_as)
    _, pairs = paired(client, name)

    wrong = [
        (exp["source_line"], exp["needs_review"], act.get("needs_review"))
        for exp, act in pairs
        if bool(act.get("needs_review")) != exp["needs_review"]
    ]
    assert wrong == [], "(line, expected needs_review, extracted)"


@pytest.mark.parametrize("name", KIMS_MART)
def test_kims_mart_meat_lines_are_flagged(client: TestClient, act_as, name: str) -> None:
    populate_catalog(client, act_as)
    items = upload(client, name)["parsed"]["items"]

    meat = [item for item in items if norm(item["name"]) == "meat"]
    assert len(meat) == sum(1 for item in expected(name)["items"] if item["name"] == "MEAT")
    assert all(item["needs_review"] for item in meat)
    assert all(item["review_reasons"] for item in meat)


def test_a_line_whose_group_is_new_to_the_catalog_is_flagged(client: TestClient, act_as) -> None:
    populate_catalog(client, act_as, exclude_groups=("Ginger Ale",))
    items = upload(client, "IMG_4255")["parsed"]["items"]

    ginger_ale = parsed_line_for(items, r"ginger\s*ale")
    assert ginger_ale["needs_review"] is True
    assert "new_group" in ginger_ale["review_reasons"]
    assert parsed_line_for(items, r"^ginger\b(?!\s*ale)")["needs_review"] is False


def test_a_corrected_line_is_grouped_the_same_way_on_the_next_receipt(client: TestClient) -> None:
    preview = upload(client, "IMG_4255")
    items = preview["parsed"]["items"]
    index = items.index(parsed_line_for(items, r"ginger\s*ale"))
    save_preview(client, preview, item_edits={index: {"group": "Soda"}})

    again = parsed_line_for(upload(client, "IMG_4255")["parsed"]["items"], r"ginger\s*ale")

    assert norm(again["group"]) == "soda"


def test_saving_keeps_group_brand_attributes_regular_price_and_deal(client: TestClient) -> None:
    receipt = save_preview(client, upload(client, "IMG_4254"))

    saved = [
        {**item, "name": item["raw_item_name"], "line": item.get("source_line")}
        for item in receipt["items"]
    ]
    pairs, missing, _ = pair_items(expected("IMG_4254")["items"], saved)
    assert not missing
    for exp, item in pairs:
        assert norm(item["group_name"]) == norm(exp["group"]), exp["name"]
        assert norm(item["brand"]) == norm(exp["brand"]), exp["name"]
        assert is_organic(item["attributes"]) == is_organic(exp["attributes"]), exp["name"]
        assert close(item["regular_price"], exp["regular_price"]), exp["name"]
        assert bool(item["deal"]) == bool(exp["deal"]), exp["name"]


def test_organic_and_regular_tomatoes_are_separate_variants_in_one_group(client: TestClient) -> None:
    regular = save_preview(client, upload(client, "IMG_5274"))
    organic = save_preview(client, upload(client, "IMG_5468"))

    def tomato(receipt: dict) -> dict:
        found = [i for i in receipt["items"] if norm(i["group_name"]) == "tomatoes"]
        assert len(found) == 1, [i["raw_item_name"] for i in receipt["items"]]
        return found[0]

    regular_tomato, organic_tomato = tomato(regular), tomato(organic)
    assert regular_tomato["product_group_id"] == organic_tomato["product_group_id"]
    assert regular_tomato["normalized_product_id"] != organic_tomato["normalized_product_id"]
    assert is_organic(organic_tomato["attributes"]) and not is_organic(regular_tomato["attributes"])
