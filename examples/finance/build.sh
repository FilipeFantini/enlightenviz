#!/bin/sh
# What a dbt project already runs. EnlightenViz comes after it, and only reads the result.
set -eu
dct exposures
dbt seed --quiet
dbt build --quiet --exclude resource_type:seed
# The next dbt command writes over the results of the tests, so they are kept.
cp target/run_results.json target/build_results.json
dbt source freshness --quiet
dbt docs generate --quiet
dct render charts/revenue.yml charts/revenue_dark.yml charts/revenue_phone.yml \
  charts/receivables.yml charts/receivables_dark.yml charts/receivables_phone.yml \
  --format html --output 'renders/{stem}.html'
