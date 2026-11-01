{{ config(materialized='view') }}

-- Staging: ทำความสะอาด + cast type + dedupe บิลที่ถูกส่งซ้ำ
-- Bronze เป็น append-only: ถ้า Spark restart แล้ว re-consume Kafka offset เดิม จะได้ event_id ซ้ำ → เก็บแถวแรกพอ
with source as (
    select * from {{ source('bronze', 'orders') }}
),

deduped as (
    select
        *,
        row_number() over (partition by order_id order by order_ts, event_id) as rn
    from source
)

select
    order_id,
    event_id,
    branch_id,
    cast(order_ts as timestamp)                     as order_ts,
    cast(order_date as date)                        as order_date,
    channel,                                        -- walk_in | delivery
    sub_channel,                                    -- dine_in | takeaway | GRAB | LINEMAN | SHOPEE
    platform_id,
    platform_order_ref,
    promo_code,
    cast(item_count as integer)                     as item_count,
    cast(gross_amount_thb as {{ dbt.type_numeric() }})                 as gross_amount_thb,
    cast(discount_amount_thb as {{ dbt.type_numeric() }})              as discount_amount_thb,
    cast(platform_funded_discount_thb as {{ dbt.type_numeric() }})     as platform_funded_discount_thb,
    cast(merchant_funded_discount_thb as {{ dbt.type_numeric() }})     as merchant_funded_discount_thb,
    cast(net_amount_thb as {{ dbt.type_numeric() }})                   as customer_paid_thb,
    payment_method,
    cast(payment_fee_thb as {{ dbt.type_numeric() }})                  as payment_fee_thb,
    source_system,
    cast(dt as date)                                as partition_date
from deduped
where rn = 1
