import socket
from collections.abc import Generator, Iterator
from contextlib import AbstractContextManager, contextmanager

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import create_engine
from sqlalchemy.orm import Session, sessionmaker
from sqlalchemy.pool import StaticPool

from app.auth import get_current_user
from app.db import Base, get_db
from app.main import app
from app.models import User

from tests import recordings


# Ticket tags + the expected-failure manifest (tests/expected_failures.txt). Locked; keep it.
pytest_plugins = ["tests.expected_failures_plugin"]


engine = create_engine(
    "sqlite://",
    connect_args={"check_same_thread": False},
    poolclass=StaticPool,
)
TestingSessionLocal = sessionmaker(autocommit=False, autoflush=False, bind=engine)

DEFAULT_USER_ID = "test-user"
OTHER_USER_ID = "other-user"


def pytest_addoption(parser: pytest.Parser) -> None:
    parser.addoption(
        "--env-file",
        default=None,
        help="load API keys for the golden tier from this .env file (backend/.env is loaded anyway)",
    )


def pytest_configure(config: pytest.Config) -> None:
    env_file = config.getoption("--env-file")
    if env_file:
        from dotenv import load_dotenv

        load_dotenv(env_file, override=True)


@pytest.fixture(autouse=True)
def no_network(request: pytest.FixtureRequest, monkeypatch: pytest.MonkeyPatch) -> None:
    """Replay-tier tests may not open network connections; golden tests may."""
    if request.node.get_closest_marker("golden"):
        return
    real_connect = socket.socket.connect

    def guarded_connect(sock: socket.socket, address) -> None:
        if sock.family in (socket.AF_INET, socket.AF_INET6):
            raise RuntimeError(f"Network access is blocked in replay-tier tests (tried {address!r}).")
        return real_connect(sock, address)

    monkeypatch.setattr(socket.socket, "connect", guarded_connect)


@pytest.fixture(autouse=True)
def replay_external_services(request: pytest.FixtureRequest, monkeypatch: pytest.MonkeyPatch) -> None:
    """Gemini extraction and geocoding replay committed recordings (tests/recordings/).

    Golden tests use the real services. A test can still monkeypatch either boundary itself.
    """
    if request.node.get_closest_marker("golden"):
        return
    monkeypatch.setattr("app.main.extract_receipt_from_image", recordings.replay_extract_receipt_from_image)
    monkeypatch.setattr("app.main.geocode_address", recordings.replay_geocode_address)
    monkeypatch.setattr("app.services.geocoding.geocode_address", recordings.replay_geocode_address)
    # Also at the HTTP boundary, so code that imported `geocode_address` elsewhere replays
    # too. A dummy key keeps `geocode_address` from short-circuiting on a missing key.
    monkeypatch.setattr(
        "app.services.geocoding.request_geocode_payload", recordings.replay_geocode_payload
    )
    monkeypatch.setenv("GOOGLE_MAPS_API_KEY", "replay-tier-placeholder")


@pytest.fixture(autouse=True)
def upload_dir(tmp_path, monkeypatch: pytest.MonkeyPatch):
    """Receipt files go to a per-test temporary directory (never backend/data/uploads)."""
    directory = tmp_path / "uploads"
    monkeypatch.setenv("RECEIPT_UPLOAD_DIR", str(directory))
    return directory


@pytest.fixture()
def db_session() -> Generator[Session, None, None]:
    Base.metadata.drop_all(bind=engine)
    Base.metadata.create_all(bind=engine)
    db = TestingSessionLocal()
    try:
        yield db
    finally:
        db.close()


class ActingUser:
    """Which user the overridden `get_current_user` returns. Starts as `test-user`."""

    def __init__(self) -> None:
        self.user_id = DEFAULT_USER_ID

    def __call__(self, user_id: str) -> AbstractContextManager[None]:
        """Switch the acting user. Use plainly, or as `with act_as("other-user"): ...` to switch back."""
        previous = self.user_id
        self.user_id = user_id

        @contextmanager
        def restore() -> Iterator[None]:
            try:
                yield
            finally:
                self.user_id = previous

        return restore()


@pytest.fixture()
def act_as() -> ActingUser:
    """Make the `client` fixture's requests run as another user, e.g. `act_as("other-user")`."""
    return ActingUser()


@pytest.fixture()
def client(db_session: Session, act_as: ActingUser) -> Generator[TestClient, None, None]:
    def override_get_db() -> Generator[Session, None, None]:
        yield db_session

    def override_get_current_user() -> User:
        user_id = act_as.user_id
        user = db_session.get(User, user_id)
        if not user:
            user = User(
                id=user_id,
                email=f"{user_id}@example.com" if user_id != DEFAULT_USER_ID else "test@example.com",
                display_name="Test User" if user_id == DEFAULT_USER_ID else user_id,
            )
            db_session.add(user)
            db_session.flush()
        return user

    app.dependency_overrides[get_db] = override_get_db
    app.dependency_overrides[get_current_user] = override_get_current_user
    with TestClient(app) as test_client:
        yield test_client
    app.dependency_overrides.clear()

