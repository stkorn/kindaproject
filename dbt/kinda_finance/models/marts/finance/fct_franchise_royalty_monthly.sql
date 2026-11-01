-- ค่า royalty และ marketing fee ที่แฟรนไชส์แต่ละสาขาต้องจ่าย HQ รายเดือน
-- สูตรตามสัญญา: royalty = max(min_royalty, net_sales_ex_vat × royalty_pct)
--                marketing fee = net_sales_ex_vat × marketing_fee_pct (ไม่มีขั้นต่ำ)
--                HQ ออกใบแจ้งหนี้ + VAT 7% ครบกำหนดวันที่ payment_due_day ของเดือนถัดไป
with sales as (
    select
        {{ month_start('order_date') }}         as month_start,
        branch_id,
        sum(revenue_ex_vat_thb)                 as net_sales_ex_vat_thb,
        sum(revenue_incl_vat_thb)               as net_sales_incl_vat_thb,
        count(*)                                as orders_completed
    from {{ ref('fct_orders') }}
    where is_revenue_recognized
    group by 1, 2
),

calc as (
    select
        s.month_start,
        {{ format_month('s.month_start') }}                              as year_month,
        s.branch_id,
        b.branch_name,
        b.franchisee_id,
        b.franchisee_name,
        s.orders_completed,
        s.net_sales_ex_vat_thb,
        b.royalty_pct,
        b.marketing_fee_pct,
        b.min_royalty_thb,
        round(s.net_sales_ex_vat_thb * b.royalty_pct, 2)                 as royalty_calculated_thb,
        round(greatest(s.net_sales_ex_vat_thb * b.royalty_pct, b.min_royalty_thb), 2) as royalty_due_thb,
        s.net_sales_ex_vat_thb * b.royalty_pct < b.min_royalty_thb       as is_minimum_applied,
        round(s.net_sales_ex_vat_thb * b.marketing_fee_pct, 2)           as marketing_fee_thb,
        b.payment_due_day,
        b.contract_start,
        b.contract_end
    from sales s
    join {{ ref('dim_branch') }} b on b.branch_id = s.branch_id
    where b.is_franchise
      and s.month_start >= {{ month_start('b.contract_start') }}
      and s.month_start <= b.contract_end
)

select
    *,
    royalty_due_thb + marketing_fee_thb                                  as total_fee_ex_vat_thb,
    round((royalty_due_thb + marketing_fee_thb) * {{ var('vat_rate') }}, 2) as vat_thb,
    round((royalty_due_thb + marketing_fee_thb) * (1 + {{ var('vat_rate') }}), 2) as total_invoice_thb,
    -- ครบกำหนด: วันที่ payment_due_day ของเดือนถัดไป  (= วันสุดท้ายของเดือน + N วัน)
    {{ add_days(month_end('month_start'), 'payment_due_day') }}          as due_date,
    'ROY-' || year_month || '-' || branch_id                             as invoice_id
from calc
