{{ config(materialized='view') }}

select
    statement_id,
    platform_id,
    cast(period_start as date)                          as period_start,
    cast(period_end as date)                            as period_end,
    cast(paid_at as date)                               as paid_at,
    cast(line_count as integer)                         as line_count,
    cast(total_payout_thb as {{ dbt.type_numeric() }})  as total_payout_thb,
    file_name
from {{ source('bronze', 'platform_settlements') }}
