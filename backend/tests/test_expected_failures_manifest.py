"""Locked guard for the expected-failure manifests.

- backend/tests/expected_failures.txt (pytest node ids, applied by
  tests/expected_failures_plugin.py as strict xfails)
- frontend/tests/expected-failures.txt (Vitest ids, applied by frontend/tests/acceptance.ts
  as `it.fails`)

Compared with the merge-base of $LOCK_BASE_REF (default origin/main), a branch may only
remove entries, i.e. flip a test to "must pass". It may add entries only for tests in
files that don't exist at the base (new acceptance tests written on that branch).
"""

import os
import subprocess
from pathlib import Path

import pytest


REPO_ROOT = Path(__file__).resolve().parents[2]
MANIFESTS = {
    # manifest path -> directory its ids' file paths are relative to
    "backend/tests/expected_failures.txt": "backend",
    "frontend/tests/expected-failures.txt": "frontend",
}
# Backend lines may end in "# comment"; frontend ids contain "#" ("[#7] ..."), so only
# whole-line comments there.
INLINE_COMMENTS = {"backend/tests/expected_failures.txt"}


def git(*args: str) -> str:
    return subprocess.run(
        ["git", *args], cwd=REPO_ROOT, check=True, capture_output=True, text=True
    ).stdout


def entries(text: str, inline_comments: bool) -> set[str]:
    lines = (line.strip() for line in text.splitlines())
    if inline_comments:
        return {line.partition("#")[0].strip() for line in lines} - {""}
    return {line for line in lines if line and not line.startswith("#")}


def merge_base() -> str:
    base_ref = os.getenv("LOCK_BASE_REF", "origin/main")
    try:
        git("rev-parse", "--verify", "--quiet", f"{base_ref}^{{commit}}")
        return git("merge-base", base_ref, "HEAD").strip()
    except (subprocess.CalledProcessError, FileNotFoundError):
        pytest.skip(f"git base ref {base_ref!r} not available")


def exists_at(ref: str, path: str) -> bool:
    try:
        git("cat-file", "-e", f"{ref}:{path}")
        return True
    except subprocess.CalledProcessError:
        return False


def read_at(ref: str, path: str) -> str:
    return git("show", f"{ref}:{path}") if exists_at(ref, path) else ""


@pytest.mark.parametrize("manifest", sorted(MANIFESTS))
def test_manifest_only_loses_entries_except_for_new_test_files(manifest: str) -> None:
    base = merge_base()
    current_path = REPO_ROOT / manifest
    inline = manifest in INLINE_COMMENTS
    current = entries(current_path.read_text(), inline) if current_path.exists() else set()

    added = current - entries(read_at(base, manifest), inline)
    root = MANIFESTS[manifest]
    not_new = sorted(
        entry for entry in added if exists_at(base, f"{root}/{entry.split('::', 1)[0]}")
    )
    assert not_new == [], (
        f"{manifest}: these tests existed at the base, so they can't be marked "
        f"expected-to-fail now (remove the lines, make the tests pass): {not_new}"
    )


def test_the_expected_failure_plugin_is_active(request: pytest.FixtureRequest) -> None:
    assert request.config.pluginmanager.hasplugin("tests.expected_failures_plugin")
