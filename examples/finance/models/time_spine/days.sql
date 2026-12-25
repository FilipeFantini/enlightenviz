-- dbt asks for a table with one row per day before it accepts a metric.
select cast(range as date) as day
from range(date '2025-01-01', date '2027-01-01', interval 1 day)
