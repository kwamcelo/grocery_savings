"""#12 Receipt files + account deletion. Locked acceptance tests.

Receipt files are written to the `upload_dir` fixture (RECEIPT_UPLOAD_DIR). Supabase is
faked at its HTTP boundary (`httpx.delete`), so the order of deletion is observed from
outside: what is left locally at the moment the Supabase user is deleted.

The abandoned-upload cleanup is the `app.jobs.purge_abandoned_uploads(db, now)` job
(`python -m app.jobs purge-uploads`).

Expected-failure ids live in tests/expected_failures.txt (see CLAUDE.md).
"""

from datetime import datetime, timedelta, timezone
from pathlib import Path

import httpx
import pytest
from fastapi.testclient import TestClient
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.models import NormalizedProduct, ProductAlias, Receipt, ReceiptItem, Store, User
from tests.acceptance_support import preview_save_payload, upload
from tests.conftest import DEFAULT_USER_ID, OTHER_USER_ID


pytestmark = pytest.mark.ticket(12)


def files_in(directory: Path) -> list[Path]:
    return sorted(path for path in directory.rglob("*") if path.is_file()) if directory.exists() else []


def save(client: TestClient, preview: dict, **overrides):
    return client.post("/receipts", json=preview_save_payload(preview) | overrides)


def utcnow() -> datetime:
    return datetime.now(timezone.utc).replace(tzinfo=None)


# ---------------------------------------------------------------- upload ids


def test_upload_returns_a_server_issued_id_that_saving_references(client: TestClient, upload_dir: Path) -> None:
    preview = upload(client, "IMG_4605")

    assert preview["upload_id"]
    assert "image_path" not in preview or preview["image_path"] is None
    assert len(files_in(upload_dir)) == 1

    response = save(client, preview)
    assert response.status_code == 200, response.text
    assert response.json()["upload_id"] == preview["upload_id"]
    assert [r["upload_id"] for r in client.get("/receipts").json()] == [preview["upload_id"]]


def test_saving_with_another_users_upload_id_is_rejected(client: TestClient, act_as) -> None:
    preview = upload(client, "IMG_4605")

    with act_as(OTHER_USER_ID):
        response = save(client, preview)
        assert 400 <= response.status_code < 500
        assert client.get("/receipts").json() == []


def test_saving_with_an_unknown_upload_id_is_rejected(client: TestClient) -> None:
    preview = upload(client, "IMG_4605")

    response = save(client, preview, upload_id="not-an-upload")

    assert 400 <= response.status_code < 500
    assert client.get("/receipts").json() == []


@pytest.mark.parametrize("path", ["/etc/passwd", "../../backend/.env", "data/uploads/someone-else.jpg"])
def test_saving_with_a_client_supplied_path_is_rejected(client: TestClient, path: str) -> None:
    preview = upload(client, "IMG_4605")

    response = save(client, preview, image_path=path)

    assert 400 <= response.status_code < 500
    assert client.get("/receipts").json() == []


def test_an_upload_can_only_be_attached_to_one_receipt(client: TestClient) -> None:
    preview = upload(client, "IMG_4605")
    assert save(client, preview).status_code == 200

    response = save(client, preview)

    assert 400 <= response.status_code < 500


# ---------------------------------------------------------------- abandoned uploads


def test_abandoned_uploads_older_than_24_hours_are_deleted(
    client: TestClient, db_session: Session, upload_dir: Path
) -> None:
    from app.jobs import purge_abandoned_uploads

    abandoned = upload(client, "IMG_4605")
    kept = upload(client, "IMG_4606")
    assert save(client, kept).status_code == 200
    assert len(files_in(upload_dir)) == 2

    assert purge_abandoned_uploads(db_session, now=utcnow() + timedelta(hours=25)) == 1

    assert len(files_in(upload_dir)) == 1
    response = save(client, abandoned)
    assert 400 <= response.status_code < 500


def test_recent_uploads_are_kept(client: TestClient, db_session: Session, upload_dir: Path) -> None:
    from app.jobs import purge_abandoned_uploads

    recent = upload(client, "IMG_4605")

    assert purge_abandoned_uploads(db_session, now=utcnow() + timedelta(hours=23)) == 0

    assert len(files_in(upload_dir)) == 1
    assert save(client, recent).status_code == 200


# ---------------------------------------------------------------- account deletion


class FakeSupabase:
    """Records local state at the moment the Supabase user is deleted."""

    def __init__(self, db: Session, upload_dir: Path, status_code: int = 200) -> None:
        self.db = db
        self.upload_dir = upload_dir
        self.status_code = status_code
        self.calls: list[dict] = []

    def local_state(self, user_id: str) -> dict:
        return {
            "files": files_in(self.upload_dir),
            "receipts": self.db.scalars(select(Receipt).where(Receipt.user_id == user_id)).all(),
            "items": self.db.scalars(select(ReceiptItem).where(ReceiptItem.user_id == user_id)).all(),
            "stores": self.db.scalars(select(Store).where(Store.user_id == user_id)).all(),
            "products": self.db.scalars(
                select(NormalizedProduct).where(NormalizedProduct.user_id == user_id)
            ).all(),
            "aliases": self.db.scalars(select(ProductAlias).where(ProductAlias.user_id == user_id)).all(),
            "user": self.db.get(User, user_id),
        }

    def delete(self, url: str, *args, **kwargs) -> httpx.Response:
        user_id = url.rstrip("/").rsplit("/", 1)[-1]
        self.calls.append({"url": url, "state": self.local_state(user_id)})
        return httpx.Response(self.status_code, request=httpx.Request("DELETE", url))


@pytest.fixture()
def supabase_admin(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("SUPABASE_URL", "https://supabase.example.test")
    monkeypatch.setenv("SUPABASE_SERVICE_ROLE_KEY", "test-service-role-placeholder")


def user_with_a_receipt(client: TestClient) -> None:
    assert save(client, upload(client, "IMG_4605")).status_code == 200


def nothing_left(state: dict) -> bool:
    return not any(state[key] for key in ("files", "receipts", "items", "stores", "products", "aliases", "user"))


def test_account_deletion_removes_files_and_rows_before_the_supabase_login(
    client: TestClient, db_session: Session, upload_dir: Path, monkeypatch: pytest.MonkeyPatch, supabase_admin
) -> None:
    user_with_a_receipt(client)
    fake = FakeSupabase(db_session, upload_dir)
    monkeypatch.setattr(httpx, "delete", fake.delete)

    response = client.delete("/account")

    assert response.status_code == 200, response.text
    assert response.json() == {"deleted": True, "auth_account_deleted": True}
    assert len(fake.calls) == 1
    assert fake.calls[0]["url"].endswith(f"/auth/v1/admin/users/{DEFAULT_USER_ID}")
    assert nothing_left(fake.calls[0]["state"]), fake.calls[0]["state"]


def test_a_supabase_failure_leaves_no_orphaned_local_data(
    client: TestClient, db_session: Session, upload_dir: Path, monkeypatch: pytest.MonkeyPatch, supabase_admin
) -> None:
    user_with_a_receipt(client)
    fake = FakeSupabase(db_session, upload_dir, status_code=500)
    monkeypatch.setattr(httpx, "delete", fake.delete)

    response = client.delete("/account")

    assert response.status_code >= 500
    db_session.rollback()  # whatever the request left uncommitted is gone
    assert nothing_left(FakeSupabase(db_session, upload_dir).local_state(DEFAULT_USER_ID))


def test_account_deletion_leaves_other_users_data_alone(
    client: TestClient, act_as, db_session: Session, upload_dir: Path, monkeypatch: pytest.MonkeyPatch, supabase_admin
) -> None:
    with act_as(OTHER_USER_ID):
        user_with_a_receipt(client)
    user_with_a_receipt(client)
    monkeypatch.setattr(httpx, "delete", FakeSupabase(db_session, upload_dir).delete)

    assert client.delete("/account").status_code == 200

    with act_as(OTHER_USER_ID):
        assert len(client.get("/receipts").json()) == 1
    assert len(files_in(upload_dir)) == 1
