{{ config(materialized='view') }}

with source as (
    select * from {{ source('bronze', 'order_items') }}
),

deduped as (
    select *,
        row_number() over (partition by order_id, line_no order by product_id) as rn
    from source
)

select
    order_id,
    cast(line_no as integer)                         as line_no,
    product_id,
    product_name                                     as pos_product_name,   -- ชื่อที่ POS ส่งมา (อาจไม่ตรง master)
    cast(qty as integer)                             as qty,
    cast(unit_price_thb as {{ dbt.type_numeric() }}) as unit_price_thb,
    cast(line_gross_thb as {{ dbt.type_numeric() }}) as line_gross_thb,
    cast(dt as date)                                 as partition_date
from deduped
where rn = 1
