{{ config(materialized='view') }}

-- หมายเหตุ: ไม่ dedupe ที่นี่! บรรทัดซ้ำ (duplicate_payout) คือสิ่งที่ reconciliation ต้องตรวจจับ
select
    statement_id,
    platform_id,
    platform_order_ref,
    merchant_branch_code                                           as branch_id,
    cast(order_date as date)                                       as order_date,
    line_type,                                                     -- payout | payout_adjusted | adjustment | duplicate_payout
    cast(gross_amount_thb as {{ dbt.type_numeric() }})             as gross_amount_thb,
    cast(merchant_funded_discount_thb as {{ dbt.type_numeric() }}) as merchant_funded_discount_thb,
    cast(platform_funded_discount_thb as {{ dbt.type_numeric() }}) as platform_funded_discount_thb,
    cast(commission_pct as {{ dbt.type_numeric() }})               as commission_pct,
    cast(commission_thb as {{ dbt.type_numeric() }})               as commission_thb,
    cast(commission_vat_thb as {{ dbt.type_numeric() }})           as commission_vat_thb,
    cast(net_payout_thb as {{ dbt.type_numeric() }})               as net_payout_thb,
    note,
    cast(dt as date)                                               as paid_at
from {{ source('bronze', 'platform_settlement_lines') }}
