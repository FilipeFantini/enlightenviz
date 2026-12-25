#!/bin/sh
# What a dbt project already runs. EnlightenViz comes after it, and only reads the result.
set -eu
dct exposures
dbt seed --quiet
dbt build --quiet --exclude resource_type:seed
dbt docs generate --quiet
dct render charts/revenue.yml charts/revenue_dark.yml charts/revenue_phone.yml \
  --format html --output 'renders/{stem}.html'
