#!/usr/bin/env python3
"""Fail if the current branch changes a locked acceptance test.

Usage (from anywhere in the repo):
    python3 scripts/check_locked_tests.py --base origin/main

Compares HEAD with its merge-base with --base. The lock list is read from the BASE
version of locked-tests.txt, so a branch can't unlock a file by editing the list.
Rules:
- a locked path may not be modified, deleted, or renamed;
- locked-tests.txt itself may only gain lines (new locks); changing or removing an
  existing line fails.
Exits 0 when clean, 1 on a violation, 2 on usage errors.
"""

import argparse
import subprocess
import sys


MANIFEST = "locked-tests.txt"


def git(*args: str) -> str:
    return subprocess.run(["git", *args], check=True, capture_output=True, text=True).stdout


def manifest_lines(text: str) -> list[str]:
    return [line.strip() for line in text.splitlines() if line.strip() and not line.startswith("#")]


def read_at(ref: str, path: str) -> str | None:
    try:
        return git("show", f"{ref}:{path}")
    except subprocess.CalledProcessError:
        return None


def changed_paths(base: str) -> list[tuple[str, list[str]]]:
    """(status, paths) for every change between base and HEAD; renames list old and new."""
    output = git("diff", "--name-status", "-M", base, "HEAD")
    changes = []
    for line in output.splitlines():
        status, *paths = line.split("\t")
        changes.append((status, paths))
    return changes


def violations(base: str) -> list[str]:
    base_manifest = read_at(base, MANIFEST)
    if base_manifest is None:
        return []  # nothing was locked at the base
    locked = set(manifest_lines(base_manifest))
    problems = []
    for status, paths in changed_paths(base):
        for path in paths:
            if path not in locked:
                continue
            if path == MANIFEST and status.startswith("M"):
                head_manifest = read_at("HEAD", MANIFEST) or ""
                removed = [
                    line for line in manifest_lines(base_manifest)
                    if line not in manifest_lines(head_manifest)
                ]
                if removed:
                    problems.append(f"{MANIFEST}: existing locks removed or changed: {removed}")
                continue
            kind = {"M": "modified", "D": "deleted", "R": "renamed", "T": "type changed"}.get(
                status[0], status
            )
            problems.append(f"{path}: locked test {kind}")
    return problems


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("--base", required=True, help="base ref, e.g. origin/main")
    args = parser.parse_args()
    try:
        merge_base = git("merge-base", args.base, "HEAD").strip()
    except subprocess.CalledProcessError:
        print(f"check_locked_tests: cannot find merge-base with {args.base!r}", file=sys.stderr)
        return 2

    problems = violations(merge_base)
    if problems:
        print("Locked acceptance tests were changed (see locked-tests.txt):")
        for problem in problems:
            print(f"  - {problem}")
        return 1
    print(f"Locked tests unchanged relative to {args.base}.")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
