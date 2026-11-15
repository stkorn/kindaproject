-- PK ของ stg_branch_channels คือคู่ (branch_id, channel_id) — ซ้ำไม่ได้
select
    branch_id
    , channel_id
    , count(*) as n_rows
from {{ ref('stg_branch_channels') }}
group by branch_id, channel_id
having count(*) > 1
