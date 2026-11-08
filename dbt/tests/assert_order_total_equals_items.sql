with

item_totals as (
    select
        order_id
        , sum(quantity * unit_price_incl_vat_thb) as items_total_thb
    from {{ ref('stg_order_items') }}
    group by order_id
)

select
    o.order_id
    , o.total_price_incl_vat_thb as order_total
    , coalesce(i.items_total_thb, 0) as items_total
from {{ ref('stg_orders') }} as o
left join item_totals as i
    on o.order_id = i.order_id
where o.total_price_incl_vat_thb != coalesce(i.items_total_thb, 0)
