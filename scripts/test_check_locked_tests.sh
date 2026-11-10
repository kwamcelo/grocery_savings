#!/usr/bin/env bash
# Self-test for scripts/check_locked_tests.py: builds a throwaway git repo and checks that
# each kind of change to a locked file is caught (and that unlocked changes are not).
set -euo pipefail

checker="$(cd "$(dirname "$0")" && pwd)/check_locked_tests.py"
tmp="$(mktemp -d)"
trap 'rm -rf "$tmp"' EXIT

g() { git -C "$tmp/repo" -c user.name=ci -c user.email=ci@example.com -c commit.gpgsign=false "$@"; }

mkdir -p "$tmp/repo/tests"
g init -q -b main
printf 'locked-tests.txt\ntests/locked.py\n' > "$tmp/repo/locked-tests.txt"
echo "locked" > "$tmp/repo/tests/locked.py"
echo "free" > "$tmp/repo/tests/free.py"
g add -A
g commit -qm base

failures=0
expect() { # expect <pass|fail> <description> <commands to make the branch change...>
  local want="$1" description="$2"
  shift 2
  g checkout -q -B scenario main
  (cd "$tmp/repo" && eval "$*")
  g add -A
  g commit -qm "$description" --allow-empty
  local got=pass
  (cd "$tmp/repo" && python3 "$checker" --base main >/dev/null) || got=fail
  if [[ "$got" == "$want" ]]; then
    echo "ok   - $description ($got)"
  else
    echo "FAIL - $description: expected $want, got $got"
    failures=$((failures + 1))
  fi
}

expect pass "unlocked test modified"      'echo changed > tests/free.py'
expect fail "locked test modified"        'echo changed > tests/locked.py'
expect fail "locked test deleted"         'rm tests/locked.py'
expect fail "locked test renamed"         'git mv tests/locked.py tests/moved.py'
expect pass "new lock appended"           'echo new > tests/new.py; echo tests/new.py >> locked-tests.txt'
expect fail "existing lock removed"       'printf "locked-tests.txt\n" > locked-tests.txt'
expect fail "manifest deleted"            'rm locked-tests.txt'

if (( failures )); then
  echo "$failures lock-check scenario(s) failed"
  exit 1
fi
echo "lock check self-test passed"
