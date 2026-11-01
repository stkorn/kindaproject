-- สรุปผล reconciliation รายเดือน × platform × สาขา สำหรับทีมบัญชี
select
    {{ month_start('order_date') }}                                 as month_start,
    {{ format_month('order_date') }}                                as year_month,
    platform_id,
    branch_id,
    count(*)                                                        as orders_total,
    sum(case when recon_status = 'matched' then 1 else 0 end)       as matched,
    sum(case when recon_status = 'matched_after_adjustment' then 1 else 0 end) as matched_after_adjustment,
    sum(case when recon_status = 'amount_mismatch' then 1 else 0 end) as amount_mismatch,
    sum(case when recon_status = 'duplicate_paid' then 1 else 0 end) as duplicate_paid,
    sum(case when recon_status = 'missing_from_platform' then 1 else 0 end) as missing_from_platform,
    sum(case when recon_status = 'pending_settlement' then 1 else 0 end) as pending_settlement,
    sum(case when recon_status = 'unknown_order' then 1 else 0 end) as unknown_order,
    sum(coalesce(expected_platform_payout_thb, 0))                  as expected_payout_thb,
    sum(paid_total_thb)                                             as paid_total_thb,
    sum(case when recon_status not in ('pending_settlement') then variance_thb else 0 end) as variance_thb,
    -- เงินที่ต้อง "ตาม" platform (ขาด) และต้อง "คืน" platform (เกิน)
    sum(case when recon_status in ('missing_from_platform','amount_mismatch') and variance_thb < 0 then -variance_thb else 0 end) as receivable_from_platform_thb,
    sum(case when recon_status in ('duplicate_paid','amount_mismatch') and variance_thb > 0 then variance_thb else 0 end)        as payable_to_platform_thb,
    round({{ safe_divide("sum(case when recon_status in ('matched','matched_after_adjustment') then 1 else 0 end)",
                         "sum(case when recon_status <> 'pending_settlement' then 1 else 0 end)") }}, 4) as match_rate
from {{ ref('fct_delivery_reconciliation') }}
group by 1, 2, 3, 4
