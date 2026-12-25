# dbt and dbt Charts, to draw this example. EnlightenViz does not need them: it reads
# what they write. The date fixes the version of everything they bring.
FROM ghcr.io/astral-sh/uv:python3.11-trixie-slim@sha256:7912fa31a978a2a88e440cac9342c3e3f0683323bd5d134ce3b05b456ff2c358
RUN uv pip install --system --no-cache --exclude-newer 2026-12-24T00:00:00Z dbt-charts==1.0.0
ENV DBT_PROFILES_DIR=. DBT_SEND_ANONYMOUS_USAGE_STATS=false HOME=/tmp
WORKDIR /project
