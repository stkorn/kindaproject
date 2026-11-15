select
    channel_id
    , settlement_type
    , settlement_days
    , settlement_weekday
from {{ ref('stg_channels') }}
where (
    settlement_type = 'days_after'
    and (settlement_days is null or settlement_weekday is not null)
)
or (
    settlement_type = 'weekly'
    and (settlement_weekday is null or settlement_days is not null)
)
