select
    order_id
    , line_no
    , count(*) as n_records
from {{ ref('stg_order_items') }}
group by order_id, line_no
having count(*) > 1
