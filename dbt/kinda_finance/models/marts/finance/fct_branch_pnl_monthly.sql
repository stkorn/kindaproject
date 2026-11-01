-- งบกำไรขาดทุนรายเดือนต่อสาขา (มุมมองเจ้าของสาขา: HQ สำหรับร้านบริษัท / แฟรนไชส์ซีสำหรับร้านแฟรนไชส์)
--
--   รายได้ (ex VAT)
-- − ต้นทุนวัตถุดิบจริง (ingredients จาก ERP)        ← actual COGS รวมของเสีย
-- − ค่าคอมมิชชั่น delivery (ex VAT ของคอม)
-- − ค่าธรรมเนียมรับชำระ
-- = กำไรขั้นต้น (gross profit)
-- − ค่าแรง − ค่าเช่า − สาธารณูปโภค
-- − royalty − marketing fee (เฉพาะแฟรนไชส์)
-- = กำไรจากการดำเนินงาน (operating profit / EBITDA อย่างง่าย)
--
-- บรรทัดเสริม: cogs_theoretical และ cogs_variance = actual − theoretical → วัดของเสีย/รั่วไหล
with revenue as (
    select
        {{ month_start('order_date') }}       as month_start,
        branch_id,
        sum(case when is_revenue_recognized then 1 else 0 end)              as orders_completed,
        sum(case when final_status in ('voided','cancelled') then 1 else 0 end) as orders_lost,
        sum(case when is_revenue_recognized then revenue_ex_vat_thb else 0 end)        as revenue_ex_vat_thb,
        sum(case when is_revenue_recognized and channel = 'walk_in' then revenue_ex_vat_thb else 0 end)  as revenue_walk_in_thb,
        sum(case when is_revenue_recognized and channel = 'delivery' then revenue_ex_vat_thb else 0 end) as revenue_delivery_thb,
        sum(case when is_revenue_recognized then cogs_theoretical_thb else 0 end)      as cogs_theoretical_thb,
        sum(case when is_revenue_recognized then platform_commission_thb else 0 end)   as platform_commission_thb,
        sum(case when is_revenue_recognized then payment_fee_thb else 0 end)           as payment_fee_thb
    from {{ ref('fct_orders') }}
    group by 1, 2
),

costs as (
    select
        {{ month_start('cost_date') }}        as month_start,
        branch_id,
        sum(case when cost_type = 'ingredients' then amount_thb else 0 end) as ingredients_actual_thb,
        sum(case when cost_type = 'labor'       then amount_thb else 0 end) as labor_thb,
        sum(case when cost_type = 'rent'        then amount_thb else 0 end) as rent_thb,
        sum(case when cost_type = 'utilities'   then amount_thb else 0 end) as utilities_thb
    from {{ ref('stg_erp__branch_daily_costs') }}
    group by 1, 2
),

royalty as (
    select month_start, branch_id, royalty_due_thb, marketing_fee_thb
    from {{ ref('fct_franchise_royalty_monthly') }}
),

hq_supply as (
    select
        cast(period_month || '-01' as date)   as month_start,
        branch_id,
        sum(amount_before_vat_thb)            as hq_supply_purchases_thb
    from {{ ref('stg_hq__supply_invoices') }}
    group by 1, 2
),

pnl as (
    select
        r.month_start,
        {{ format_month('r.month_start') }}                          as year_month,
        r.branch_id,
        b.branch_name,
        b.region,
        b.ownership,
        r.orders_completed,
        r.orders_lost,
        r.revenue_ex_vat_thb,
        r.revenue_walk_in_thb,
        r.revenue_delivery_thb,
        coalesce(c.ingredients_actual_thb, 0)                        as cogs_actual_thb,
        r.cogs_theoretical_thb,
        coalesce(c.ingredients_actual_thb, 0) - r.cogs_theoretical_thb as cogs_variance_thb,
        r.platform_commission_thb,
        r.payment_fee_thb,
        coalesce(c.labor_thb, 0)                                     as labor_thb,
        coalesce(c.rent_thb, 0)                                      as rent_thb,
        coalesce(c.utilities_thb, 0)                                 as utilities_thb,
        coalesce(ro.royalty_due_thb, 0)                              as royalty_thb,
        coalesce(ro.marketing_fee_thb, 0)                            as marketing_fee_thb,
        coalesce(h.hq_supply_purchases_thb, 0)                       as hq_supply_purchases_thb
    from revenue r
    join {{ ref('dim_branch') }} b on b.branch_id = r.branch_id
    left join costs c      on c.month_start = r.month_start and c.branch_id = r.branch_id
    left join royalty ro   on ro.month_start = r.month_start and ro.branch_id = r.branch_id
    left join hq_supply h  on h.month_start = r.month_start and h.branch_id = r.branch_id
)

select
    *,
    revenue_ex_vat_thb - cogs_actual_thb - platform_commission_thb - payment_fee_thb          as gross_profit_thb,
    revenue_ex_vat_thb - cogs_actual_thb - platform_commission_thb - payment_fee_thb
        - labor_thb - rent_thb - utilities_thb - royalty_thb - marketing_fee_thb              as operating_profit_thb,
    round({{ safe_divide('revenue_ex_vat_thb - cogs_actual_thb - platform_commission_thb - payment_fee_thb', 'revenue_ex_vat_thb') }}, 4) as gross_margin_pct,
    round({{ safe_divide('revenue_ex_vat_thb - cogs_actual_thb - platform_commission_thb - payment_fee_thb - labor_thb - rent_thb - utilities_thb - royalty_thb - marketing_fee_thb', 'revenue_ex_vat_thb') }}, 4) as operating_margin_pct,
    round({{ safe_divide('cogs_actual_thb', 'revenue_ex_vat_thb') }}, 4)                    as food_cost_pct,
    round({{ safe_divide('labor_thb', 'revenue_ex_vat_thb') }}, 4)                          as labor_cost_pct,
    round({{ safe_divide('revenue_delivery_thb', 'revenue_ex_vat_thb') }}, 4)               as delivery_mix_pct
from pnl
