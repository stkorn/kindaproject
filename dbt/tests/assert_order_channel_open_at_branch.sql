-- ADR-007: บิลทุกใบต้องมาจากช่องทางที่สาขานั้นเปิดอยู่
-- relationships แบบคอลัมน์เดียวตรวจไม่ได้ (grab มีอยู่จริง แต่ CPN01 อาจไม่ได้เปิด grab) จึงต้องตรวจทั้งคู่
select
    o.order_id
    , o.branch_id
    , o.channel_id
from {{ ref('stg_orders') }} as o
left join {{ ref('stg_branch_channels') }} as bc
    on
        o.branch_id = bc.branch_id
        and o.channel_id = bc.channel_id
where bc.branch_id is null
