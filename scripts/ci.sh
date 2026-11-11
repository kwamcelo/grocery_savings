#!/usr/bin/env bash
# The single CI gate. Run it locally before opening a PR; GitHub Actions runs the same
# script (.github/workflows/ci.yml).
#
#   scripts/ci.sh
#
# Steps: locked-test check, backend pytest (replay tier: recorded Gemini/geocoding, no
# network, no keys), frontend lint, Vitest, build.
#
# Expects dependencies to be installed already: backend/.venv (or an active Python env)
# with requirements.txt, and frontend/node_modules (`npm ci`).
#
# LOCK_BASE_REF sets the ref the locked-test check compares against (default: origin/main;
# skipped with a notice if that ref isn't available).
set -euo pipefail

repo_root="$(cd "$(dirname "$0")/.." && pwd)"
cd "$repo_root"

step() { printf '\n==> %s\n' "$*"; }

step "Locked acceptance tests"
bash scripts/test_check_locked_tests.sh
lock_base="${LOCK_BASE_REF:-origin/main}"
if git rev-parse --verify --quiet "$lock_base^{commit}" >/dev/null; then
  python3 scripts/check_locked_tests.py --base "$lock_base"
else
  echo "Base ref '$lock_base' not found; skipping locked-test check."
fi

step "Backend tests (replay tier)"
(
  cd backend
  if [[ -z "${VIRTUAL_ENV:-}" && -f .venv/bin/activate ]]; then
    # shellcheck disable=SC1091
    source .venv/bin/activate
  fi
  pytest
)

step "Frontend lint"
(cd frontend && npm run lint)

step "Frontend tests (Vitest)"
(cd frontend && npm test)

step "Frontend build"
(cd frontend && npm run build)

step "CI passed"
