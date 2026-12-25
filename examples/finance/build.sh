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
for board in revenue receivables; do
  dct render "charts/$board.yml" "charts/${board}_dark.yml" \
    "charts/${board}_phone.yml" "charts/${board}_phone_dark.yml" \
    --format html --output 'renders/{stem}.html'
done
