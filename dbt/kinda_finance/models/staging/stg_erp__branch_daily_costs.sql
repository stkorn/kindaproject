{{ config(materialized='view') }}

select
    branch_id,
    cast(cost_date as date)                        as cost_date,
    cost_type,                                     -- ingredients | labor | rent | utilities
    cast(amount_thb as {{ dbt.type_numeric() }})   as amount_thb,
    source_system
from {{ source('bronze', 'branch_daily_costs') }}
