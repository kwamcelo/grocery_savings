from fastapi.testclient import TestClient

from tests.conftest import OTHER_USER_ID, ActingUser


RECEIPT = {
    "store_name": "Demo Market",
    "store_location_text": None,
    "purchased_at": "2026-06-08",
    "raw_text": "Demo Market\nMilk 2L 4.99",
    "items": [{"name": "Milk", "quantity": "2", "unit": "l", "price": 4.99}],
}


def test_second_user_sees_only_their_own_receipts(client: TestClient, act_as: ActingUser) -> None:
    assert client.post("/receipts", json=RECEIPT).status_code == 200

    with act_as(OTHER_USER_ID):
        assert client.get("/account").json()["id"] == OTHER_USER_ID
        assert client.get("/receipts").json() == []
        other_receipt = {**RECEIPT, "store_name": "Other Market"}
        assert client.post("/receipts", json=other_receipt).status_code == 200
        assert [r["store_name"] for r in client.get("/receipts").json()] == ["Other Market"]

    assert [r["store_name"] for r in client.get("/receipts").json()] == ["Demo Market"]
