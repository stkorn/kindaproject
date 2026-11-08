select
    order_id
    , platform_order_ref
from {{ ref('stg_orders') }}
where channel_id = 'walk_in'
    and platform_order_ref is not null
