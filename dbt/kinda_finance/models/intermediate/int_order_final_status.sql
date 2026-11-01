-- หา "สถานะสุดท้าย" ของแต่ละบิลจาก event stream
-- ทำไมไม่ใช้ status ใน orders? เพราะ POS ส่ง 'created' ตอนเปิดบิล แล้วส่ง event เปลี่ยนสถานะตามมา
-- late-arriving event ทำให้บิลที่เมื่อวาน 'open' วันนี้กลายเป็น 'completed' → fct_orders จึงต้อง incremental แบบ lookback
with events as (
    select * from {{ ref('stg_pos__order_status_events') }}
),

latest as (
    select
        order_id,
        status                                              as final_status,
        event_ts                                            as final_status_ts,
        reason                                              as final_status_reason,
        row_number() over (partition by order_id order by event_ts desc, event_id desc) as rn
    from events
),

milestones as (
    select
        order_id,
        min(case when status = 'created' then event_ts end)          as created_ts,
        min(case when status = 'accepted' then event_ts end)         as accepted_ts,
        min(case when status = 'ready_for_pickup' then event_ts end) as ready_ts,
        min(case when status = 'completed' then event_ts end)        as completed_ts,
        count(*)                                                     as event_count
    from events
    group by order_id
)

select
    m.order_id,
    l.final_status,
    l.final_status_ts,
    l.final_status_reason,
    m.created_ts,
    m.accepted_ts,
    m.ready_ts,
    m.completed_ts,
    m.event_count,
    -- เวลาเตรียมของ (นาที) สำหรับ delivery: accepted → ready
    {{ dbt.datediff('m.accepted_ts', 'm.ready_ts', 'minute') }} as prep_minutes
from milestones m
join latest l on l.order_id = m.order_id and l.rn = 1
