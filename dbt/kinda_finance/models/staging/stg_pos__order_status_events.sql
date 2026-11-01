{{ config(materialized='view') }}

with source as (
    select * from {{ source('bronze', 'order_status_events') }}
),

deduped as (
    select *,
        row_number() over (partition by event_id order by event_ts) as rn
    from source
)

select
    event_id,
    order_id,
    branch_id,
    status,
    cast(event_ts as timestamp) as event_ts,
    reason,
    cast(dt as date)            as partition_date
from deduped
where rn = 1
