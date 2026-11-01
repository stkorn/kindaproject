-- กระทบยอด (reconcile) ออเดอร์ delivery ใน POS กับเงินที่ platform โอนให้จริง — ระดับออเดอร์
--
-- ฝั่งซ้าย  : fct_orders ที่ channel = delivery และ completed  → expected_platform_payout_thb
-- ฝั่งขวา   : settlement lines รวมตาม platform_order_ref   → paid_total, จำนวนบรรทัด, adjustment
-- จับคู่ด้วย (platform_id, platform_order_ref) แบบ FULL OUTER JOIN เพื่อเห็นทั้ง "เรามีแต่เขาไม่จ่าย" และ "เขาจ่ายแต่เราไม่มี"
--
-- recon_status:
--   matched                  จ่ายตรงตามคาด (±0.05 บาท)
--   matched_after_adjustment มี adjustment ตามมาแล้วยอดรวมตรง
--   amount_mismatch          ยอดไม่ตรง → ดู variance_thb
--   duplicate_paid           มี payout มากกว่า 1 บรรทัด → ต้องคืน platform
--   missing_from_platform    ร้านส่งของแล้วแต่ไม่ถูกจ่าย และรอบตัดยอดผ่านไปแล้ว → เปิดเคส
--   pending_settlement       ยังไม่ถึงรอบจ่าย (ไม่ใช่ปัญหา)
--   unknown_order            platform จ่ายให้ออเดอร์ที่ POS ไม่มี → สอบสวน
with expected as (
    select
        order_id, branch_id, order_date, platform_id, platform_order_ref,
        revenue_incl_vat_thb, platform_commission_thb, platform_commission_vat_thb,
        expected_platform_payout_thb
    from {{ ref('fct_orders') }}
    where channel = 'delivery' and is_revenue_recognized
),

paid as (
    select
        platform_id,
        platform_order_ref,
        min(branch_id)                                                             as settled_branch_id,
        min(order_date)                                                            as settled_order_date,
        sum(case when line_type in ('payout','payout_adjusted','duplicate_payout') then 1 else 0 end) as payout_lines,
        sum(case when line_type = 'adjustment' then 1 else 0 end)                  as adjustment_lines,
        sum(case when line_type in ('payout','payout_adjusted','duplicate_payout') then net_payout_thb else 0 end) as paid_payout_thb,
        sum(case when line_type = 'adjustment' then net_payout_thb else 0 end)     as paid_adjustment_thb,
        sum(net_payout_thb)                                                        as paid_total_thb,
        sum(commission_thb)                                                        as platform_commission_charged_thb,
        min(paid_at)                                                               as first_paid_at,
        max(paid_at)                                                               as last_paid_at,
        {{ dbt.listagg('statement_id', "','", "order by statement_id") }}          as statement_ids
    from {{ ref('stg_platform__settlement_lines') }}
    group by 1, 2
),

-- รอบตัดยอดล่าสุดที่แต่ละ platform ออก statement แล้ว → ใช้ตัดสินว่า "ยังไม่ถึงรอบ" หรือ "หายจริง"
last_settled as (
    select platform_id, max(period_end) as last_period_end
    from {{ ref('stg_platform__settlements') }}
    group by 1
),

joined as (
    select
        coalesce(e.platform_id, p.platform_id)                 as platform_id,
        coalesce(e.platform_order_ref, p.platform_order_ref)   as platform_order_ref,
        e.order_id,
        coalesce(e.branch_id, p.settled_branch_id)             as branch_id,
        coalesce(e.order_date, p.settled_order_date)           as order_date,
        e.revenue_incl_vat_thb,
        e.platform_commission_thb                              as expected_commission_thb,
        p.platform_commission_charged_thb,
        e.expected_platform_payout_thb,
        coalesce(p.payout_lines, 0)                            as payout_lines,
        coalesce(p.adjustment_lines, 0)                        as adjustment_lines,
        coalesce(p.paid_payout_thb, 0)                         as paid_payout_thb,
        coalesce(p.paid_adjustment_thb, 0)                     as paid_adjustment_thb,
        coalesce(p.paid_total_thb, 0)                          as paid_total_thb,
        p.first_paid_at,
        p.last_paid_at,
        p.statement_ids,
        ls.last_period_end
    from expected e
    full outer join paid p
        on p.platform_id = e.platform_id and p.platform_order_ref = e.platform_order_ref
    left join last_settled ls on ls.platform_id = coalesce(e.platform_id, p.platform_id)
)

select
    *,
    round(paid_total_thb - coalesce(expected_platform_payout_thb, 0), 2)  as variance_thb,
    case
        when order_id is null                                                   then 'unknown_order'
        when payout_lines = 0 and adjustment_lines = 0
             and (last_period_end is null or order_date > last_period_end)      then 'pending_settlement'
        when payout_lines = 0 and adjustment_lines = 0                          then 'missing_from_platform'
        when payout_lines > 1                                                   then 'duplicate_paid'
        when abs(paid_total_thb - expected_platform_payout_thb) <= 0.05
             and adjustment_lines > 0                                           then 'matched_after_adjustment'
        when abs(paid_total_thb - expected_platform_payout_thb) <= 0.05         then 'matched'
        else 'amount_mismatch'
    end                                                                         as recon_status
from joined
