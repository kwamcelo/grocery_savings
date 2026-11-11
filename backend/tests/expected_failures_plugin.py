"""Locked pytest plugin: ticket tags and the expected-failure manifest.

- `@pytest.mark.ticket(N)` tags an acceptance test with the GitHub issue it belongs to.
  `pytest --ticket N` runs only that ticket's tests (repeatable).
- tests/expected_failures.txt lists the node ids of acceptance tests that are expected to
  fail until their ticket lands. Each listed test is marked `xfail(strict=True)`: it must
  fail, and if it starts passing the run fails ("XPASS(strict)"). A ticket agent's job is
  to make its tests pass and then delete their lines from the manifest; the locked test
  files themselves are never edited.

The manifest is not locked, but tests/test_expected_failures_manifest.py (locked) checks
that a branch only removes lines from it, except for tests in files that are new on the
branch.

Manifest format: one node id per line, as printed by `pytest -q`; `#` starts a comment.
A listed id that doesn't exist in a collected file is a usage error, so typos and stale
entries are caught.
"""

from pathlib import Path

import pytest


MANIFEST = Path(__file__).resolve().parent / "expected_failures.txt"


def read_manifest(path: Path = MANIFEST) -> dict[str, str]:
    """node id -> comment (usually the ticket)."""
    if not path.exists():
        return {}
    entries = {}
    for raw_line in path.read_text().splitlines():
        line, _, comment = raw_line.partition("#")
        node_id = line.strip()
        if node_id:
            entries[node_id] = comment.strip()
    return entries


def pytest_addoption(parser: pytest.Parser) -> None:
    parser.addoption(
        "--ticket",
        action="append",
        type=int,
        default=[],
        help="run only acceptance tests tagged @pytest.mark.ticket(N) (repeatable)",
    )


def pytest_configure(config: pytest.Config) -> None:
    config.addinivalue_line(
        "markers",
        "ticket(n): acceptance test for GitHub issue #n (see tests/expected_failures.txt)",
    )


def ticket_of(item: pytest.Item) -> int | None:
    marker = item.get_closest_marker("ticket")
    return int(marker.args[0]) if marker and marker.args else None


def pytest_collection_modifyitems(config: pytest.Config, items: list[pytest.Item]) -> None:
    wanted_tickets = set(config.getoption("--ticket"))
    if wanted_tickets:
        selected = [item for item in items if ticket_of(item) in wanted_tickets]
        deselected = [item for item in items if ticket_of(item) not in wanted_tickets]
        if deselected:
            config.hook.pytest_deselected(items=deselected)
        items[:] = selected

    manifest = read_manifest()
    collected_ids = set()
    collected_files = set()
    for item in items:
        collected_ids.add(item.nodeid)
        collected_files.add(item.nodeid.split("::", 1)[0])
        if item.nodeid in manifest:
            ticket = ticket_of(item)
            reason = f"expected to fail until #{ticket} lands" if ticket else manifest[item.nodeid]
            item.add_marker(pytest.mark.xfail(strict=True, reason=reason))

    unknown = [
        node_id
        for node_id in manifest
        if node_id.split("::", 1)[0] in collected_files and node_id not in collected_ids
    ]
    # Selecting single tests or deselecting (-k, -m, --ticket) hides valid ids; only
    # complain on runs that collect whole files.
    filtered = (
        wanted_tickets
        or config.getoption("keyword")
        or config.getoption("markexpr") not in ("", "not golden")
        or any("::" in str(arg) for arg in config.args)
    )
    if unknown and not filtered:
        raise pytest.UsageError(
            "tests/expected_failures.txt lists tests that don't exist:\n  " + "\n  ".join(unknown)
        )
