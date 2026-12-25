# dbt's own example, built by dbt 2: a project that is not ours, at a fixed commit. It has no
# licence file, so it is fetched here and never copied into this repository.
FROM ghcr.io/astral-sh/uv:python3.11-trixie-slim@sha256:7912fa31a978a2a88e440cac9342c3e3f0683323bd5d134ce3b05b456ff2c358
RUN apt-get -qq update && apt-get -qq install -y --no-install-recommends git ca-certificates >/dev/null
RUN uv pip install -q --system --no-cache --exclude-newer 2026-12-24T00:00:00Z dbt==2.0.20
ENV DBT_PROFILES_DIR=. DBT_SEND_ANONYMOUS_USAGE_STATS=false HOME=/tmp
WORKDIR /shop
ADD https://github.com/dbt-labs/jaffle-shop.git#5beb145b00f5465ec759cfcdd9745e858818cf95 .
COPY profiles.yml enlightenviz.toml ./
# Its package-lock.yml fixes the packages that this fetches.
RUN dbt deps
# After a build, `dbt docs generate --write-catalog` writes no catalog in this version.
RUN dbt seed --vars "load_source_data: true" \
 && dbt build \
 && cp target/run_results.json target/build_results.json \
 && dbt compile --write-catalog \
 && test -f target/catalog.json
