#!/bin/sh
# Build what a release publishes, in dist/: the package, and its bill of materials, which
# lists what it installs. The release's tag, if given, must be the version.
set -eu
cd "$(dirname "$0")/.."
uv=ghcr.io/astral-sh/uv:python3.11-trixie-slim@sha256:7912fa31a978a2a88e440cac9342c3e3f0683323bd5d134ce3b05b456ff2c358

mkdir -p dist
docker run --rm --init --name enlightenviz-package --user "$(id -u):$(id -g)" -e HOME=/tmp \
  -v "$PWD:/repo:ro" -v "$PWD/dist:/dist" "$uv" sh -euc '
  fail() { echo "::error::$1"; exit 1; }
  mkdir /tmp/package
  cd /repo
  cp -r pyproject.toml uv.lock README.md LICENSE src /tmp/package
  cd /tmp/package
  version=$(uv version --short)
  [ -z "$1" ] || [ "$1" = "v$version" ] || fail "The tag is $1 and pyproject.toml says $version. Tag the commit that raised the version."

  # On PyPI the README has no repository around it, so its links need the whole address.
  tree=${1:-main}
  sed -E -i \
    -e "s#src=\"(docs/[^\"]+)\"#src=\"https://raw.githubusercontent.com/FilipeFantini/enlightenviz/$tree/\\1\"#g" \
    -e "s#\]\(([A-Za-z][A-Za-z0-9_./-]*(\#[^)]*)?)\)#](https://github.com/FilipeFantini/enlightenviz/blob/$tree/\\1)#g" README.md
  if grep -noE "(\]\(|src=\"|href=\")[^\")]*" README.md | grep -vE "(\]\(|\")(https://|#)"; then
    fail "These links of the README would lead nowhere on PyPI. Correct the sed in dev/package.sh."
  fi

  uv build -q --out-dir /dist
  uv export -q --frozen --no-dev --format cyclonedx1.5 -o "/dist/enlightenviz-$version.cdx.json" > /dev/null
  # As a person would install it, so that a file missing from the package shows here.
  uv tool run -q --from "/dist/enlightenviz-$version-py3-none-any.whl" enlightenviz --help > /dev/null
  ls -l /dist
' sh "${1:-}"
