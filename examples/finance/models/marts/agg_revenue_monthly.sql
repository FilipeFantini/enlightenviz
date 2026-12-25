select
    revenue_month,
    sum(amount) as revenue,
    count(*) as invoices
from {{ ref('fct_revenue') }}
group by revenue_month
