-- งบกำไรขาดทุนของ "บริษัทแม่" (HQ) รายเดือน — รายได้ของ HQ มาจาก 4 ทาง
--   1. กำไรจากร้านที่ HQ เป็นเจ้าของเอง (operating profit ของสาขา ownership = HQ)
--   2. Royalty จากแฟรนไชส์
--   3. Marketing fund จากแฟรนไชส์ (ควรใช้ทำการตลาดคืน แต่รับรู้เป็นรายได้ก่อน)
--   4. กำไรจากการขายวัตถุดิบให้แฟรนไชส์ (markup ส่วนที่เกินต้นทุน)
with own_stores as (
    select month_start, year_month,
        sum(revenue_ex_vat_thb)      as own_store_revenue_thb,
        sum(operating_profit_thb)    as own_store_operating_profit_thb
    from {{ ref('fct_branch_pnl_monthly') }}
    where ownership = 'HQ'
    group by 1, 2
),

franchise_fees as (
    select month_start, year_month,
        sum(royalty_due_thb)         as royalty_income_thb,
        sum(marketing_fee_thb)       as marketing_fund_income_thb,
        count(*)                     as franchise_branches_billed
    from {{ ref('fct_franchise_royalty_monthly') }}
    group by 1, 2
),

supply as (
    select
        cast(period_month || '-01' as date)                        as month_start,
        period_month                                               as year_month,
        sum(amount_before_vat_thb)                                 as supply_sales_thb,
        -- margin = ส่วน markup: amount × m / (1 + m)
        sum(amount_before_vat_thb * {{ var('hq_supply_markup_pct', 0.12) }} / (1 + {{ var('hq_supply_markup_pct', 0.12) }})) as supply_margin_thb
    from {{ ref('stg_hq__supply_invoices') }}
    group by 1, 2
),

months as (
    select month_start, year_month from own_stores
    union distinct select month_start, year_month from franchise_fees
    union distinct select month_start, year_month from supply
)

select
    m.month_start,
    m.year_month,
    coalesce(o.own_store_revenue_thb, 0)            as own_store_revenue_thb,
    coalesce(o.own_store_operating_profit_thb, 0)   as own_store_operating_profit_thb,
    coalesce(f.franchise_branches_billed, 0)        as franchise_branches_billed,
    coalesce(f.royalty_income_thb, 0)               as royalty_income_thb,
    coalesce(f.marketing_fund_income_thb, 0)        as marketing_fund_income_thb,
    coalesce(s.supply_sales_thb, 0)                 as supply_sales_thb,
    round(coalesce(s.supply_margin_thb, 0), 2)      as supply_margin_thb,
    round(coalesce(o.own_store_operating_profit_thb, 0) + coalesce(f.royalty_income_thb, 0)
        + coalesce(f.marketing_fund_income_thb, 0) + coalesce(s.supply_margin_thb, 0), 2) as hq_total_contribution_thb
from months m
left join own_stores o     on o.month_start = m.month_start
left join franchise_fees f on f.month_start = m.month_start
left join supply s         on s.month_start = m.month_start
