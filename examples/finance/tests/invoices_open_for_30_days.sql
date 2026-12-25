-- Someone should call these customers. It is not an error in the data, so it only warns.
{{ config(severity='warn') }}
select invoice_id
from {{ ref('fct_revenue') }}
where not is_paid
    and issued_on < (select max(issued_on) from {{ ref('fct_revenue') }}) - interval 30 day
