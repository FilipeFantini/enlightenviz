select
    invoice_id,
    issued_on,
    date_trunc('month', issued_on)::date as revenue_month,
    product_line,
    country,
    amount,
    paid_on is not null as is_paid
from {{ ref('stg_erp__invoices') }}
