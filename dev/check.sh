#!/bin/sh
# Every check of the code, in containers. CI runs this same file. With --fix, it first
# corrects the format and what the linter can correct.
set -eu
cd "$(dirname "$0")/.."
uv=ghcr.io/astral-sh/uv:python3.11-trixie-slim@sha256:7912fa31a978a2a88e440cac9342c3e3f0683323bd5d134ce3b05b456ff2c358
osv=ghcr.io/google/osv-scanner@sha256:d643fe87a1690564aad3675d994a2b602b03ac8284f54ee832b2222d0c0c2612

in_uv() {
  docker run --rm --init --name enlightenviz-check --user "$(id -u):$(id -g)" \
    -e HOME=/tmp -e UV_PROJECT_ENVIRONMENT=/tmp/venv -v "$PWD:/repo" -w /repo "$uv" sh -euc "$1"
}

if [ "${1:-}" = "--fix" ]; then
  in_uv 'uv run -q --frozen ruff check --fix-only; uv run -q --frozen ruff format'
fi

in_uv '
  fail() { echo "::error::$1"; exit 1; }
  uv lock --check -q || fail "uv.lock does not match pyproject.toml. Run: uv lock"
  uv sync -q --frozen
  export PATH=/tmp/venv/bin:$PATH
  ruff format --check || fail "The format differs. Run: dev/check.sh --fix"
  ruff check || fail "The linter found the lines above. Each says its rule; dev/check.sh --fix corrects some. Over 15 in C901: split the function."
  mypy || fail "The types do not match, in the lines above."
  pytest -q --cov=enlightenviz --cov-report=term || fail "A test failed. Fix the code; change the test only if the behaviour was meant to change."
  UV_PROJECT_ENVIRONMENT=/tmp/newest uv run -q --frozen --python 3.14 pytest -q -p no:cacheprovider || fail "A test failed in Python 3.14 alone."
'

lock=$(mktemp -d)
trap 'rm -rf "$lock"' EXIT
in_uv 'uv export -q --frozen --no-dev --no-emit-project' > "$lock/requirements.txt"
docker run --rm -v "$lock:/lock:ro" "$osv" scan source --lockfile requirements.txt:/lock/requirements.txt || {
  echo "::error::A runtime package has a known vulnerability, or the scan failed. If it is the first, raise its version in uv.lock."
  exit 1
}
