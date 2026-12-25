#!/bin/sh
# Draw the finance example with the real dbt and dbt Charts, build its site with the package
# as it would be installed, and open it in three browsers. CI runs this same file.
set -eu
cd "$(dirname "$0")/.."
uv=ghcr.io/astral-sh/uv:python3.11-trixie-slim@sha256:7912fa31a978a2a88e440cac9342c3e3f0683323bd5d134ce3b05b456ff2c358
me="$(id -u):$(id -g)"

docker build -q -t enlightenviz-example examples/finance &
example=$!
docker build -q -t enlightenviz-browsers tests/browser
wait "$example"

docker run --rm --init --name enlightenviz-example --network none --user "$me" \
  -v "$PWD/examples/finance:/project" enlightenviz-example ./build.sh
docker run --rm --init --name enlightenviz-build --user "$me" -e HOME=/tmp -v "$PWD:/repo" -w /repo "$uv" \
  sh -euc 'uv build -q --wheel -o /tmp/wheel
           uv tool run -q --from /tmp/wheel/*.whl enlightenviz build --config examples/finance/enlightenviz.toml'

# One container for each browser, at the same time. The other tests' conftest needs the package.
in_browser() {
  docker run --rm --init --name "enlightenviz-$1" --network none --user "$me" -e HOME=/tmp \
    -v "$PWD:/repo:ro" enlightenviz-browsers \
    python -m pytest -q -p no:cacheprovider --noconftest tests/browser -k "$1"
}
in_browser chromium & chromium=$!
in_browser firefox & firefox=$!
in_browser webkit & webkit=$!
failed=
wait "$chromium" || failed="$failed chromium"
wait "$firefox" || failed="$failed firefox"
wait "$webkit" || failed="$failed webkit"
if [ -n "$failed" ]; then
  echo "::error::A page does not behave in:$failed. The names of the failed tests above say what."
  exit 1
fi
