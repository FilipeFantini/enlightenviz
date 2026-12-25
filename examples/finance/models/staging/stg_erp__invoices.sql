select
    invoice_id,
    issued_on,
    paid_on,
    product_line,
    country,
    amount::decimal(12, 2) as amount
from {{ source('erp', 'invoices') }}
