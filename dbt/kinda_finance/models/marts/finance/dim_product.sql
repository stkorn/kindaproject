-- มิติสินค้า พร้อมราคาปัจจุบัน (ราคาย้อนหลังอยู่ที่ dim_product_price_history)
with current_price as (
    select product_id, price_thb,
        row_number() over (partition by product_id order by effective_from desc) as rn
    from {{ ref('seed_product_prices') }}
)
select
    p.product_id,
    p.product_name,
    p.category,
    p.subcategory,
    cast(p.unit_cost_thb as {{ dbt.type_numeric() }})   as unit_cost_thb,
    cast(cp.price_thb as {{ dbt.type_numeric() }})      as current_price_thb,
    round(1 - p.unit_cost_thb / cp.price_thb, 4)         as current_gross_margin_pct
from {{ ref('seed_products') }} p
left join current_price cp on cp.product_id = p.product_id and cp.rn = 1
