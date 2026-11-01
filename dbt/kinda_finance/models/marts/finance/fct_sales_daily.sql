-- ยอดขายรายวัน × สาขา × ช่องทาง — ตารางหลักของ dashboard ยอดขาย
-- ใช้ dim_date เป็น spine เพื่อให้วันที่ไม่มีบิลยังมีแถว (ยอด 0) → กราฟไม่มีช่องโหว่
with spine as (
    select d.date_day, b.branch_id, c.channel
    from {{ ref('dim_date') }} d
    cross join {{ ref('dim_branch') }} b
    cross join (select 'walk_in' as channel union all select 'delivery' as channel) c
    where d.date_day >= b.opened_date
      and d.date_day <= (select max(order_date) from {{ ref('fct_orders') }})
),

agg as (
    select
        order_date,
        branch_id,
        channel,
        count(*)                                                                  as orders_total,
        sum(case when is_revenue_recognized then 1 else 0 end)                    as orders_completed,
        sum(case when final_status = 'voided' then 1 else 0 end)                  as orders_voided,
        sum(case when final_status = 'cancelled' then 1 else 0 end)               as orders_cancelled,
        sum(case when is_revenue_recognized then item_qty else 0 end)             as items_sold,
        sum(case when is_revenue_recognized then gross_amount_thb else 0 end)     as gross_sales_thb,
        sum(case when is_revenue_recognized then merchant_funded_discount_thb else 0 end) as merchant_discount_thb,
        sum(case when is_revenue_recognized then revenue_incl_vat_thb else 0 end) as revenue_incl_vat_thb,
        sum(case when is_revenue_recognized then revenue_ex_vat_thb else 0 end)   as revenue_ex_vat_thb,
        sum(case when is_revenue_recognized then output_vat_thb else 0 end)       as output_vat_thb,
        sum(case when is_revenue_recognized then cogs_theoretical_thb else 0 end) as cogs_theoretical_thb,
        sum(case when is_revenue_recognized then platform_commission_thb else 0 end) as platform_commission_thb,
        sum(case when is_revenue_recognized then payment_fee_thb else 0 end)      as payment_fee_thb,
        sum(case when is_revenue_recognized then contribution_margin_thb else 0 end) as contribution_margin_thb,
        sum(case when is_revenue_recognized then bread_gross_thb else 0 end)      as bread_gross_thb,
        sum(case when is_revenue_recognized then drink_gross_thb else 0 end)      as drink_gross_thb
    from {{ ref('fct_orders') }}
    group by 1, 2, 3
)

select
    s.date_day                                              as sales_date,
    s.branch_id,
    b.branch_name,
    b.region,
    b.ownership,
    s.channel,
    coalesce(a.orders_total, 0)                             as orders_total,
    coalesce(a.orders_completed, 0)                         as orders_completed,
    coalesce(a.orders_voided, 0)                            as orders_voided,
    coalesce(a.orders_cancelled, 0)                         as orders_cancelled,
    coalesce(a.items_sold, 0)                               as items_sold,
    coalesce(a.gross_sales_thb, 0)                          as gross_sales_thb,
    coalesce(a.merchant_discount_thb, 0)                    as merchant_discount_thb,
    coalesce(a.revenue_incl_vat_thb, 0)                     as revenue_incl_vat_thb,
    coalesce(a.revenue_ex_vat_thb, 0)                       as revenue_ex_vat_thb,
    coalesce(a.output_vat_thb, 0)                           as output_vat_thb,
    coalesce(a.cogs_theoretical_thb, 0)                     as cogs_theoretical_thb,
    coalesce(a.platform_commission_thb, 0)                  as platform_commission_thb,
    coalesce(a.payment_fee_thb, 0)                          as payment_fee_thb,
    coalesce(a.contribution_margin_thb, 0)                  as contribution_margin_thb,
    coalesce(a.bread_gross_thb, 0)                          as bread_gross_thb,
    coalesce(a.drink_gross_thb, 0)                          as drink_gross_thb,
    round({{ safe_divide('a.revenue_incl_vat_thb', 'a.orders_completed') }}, 2)  as avg_bill_thb,
    round({{ safe_divide('a.orders_voided + a.orders_cancelled', 'a.orders_total') }}, 4) as cancel_rate,
    round({{ safe_divide('a.contribution_margin_thb', 'a.revenue_ex_vat_thb') }}, 4) as contribution_margin_pct
from spine s
left join agg a on a.order_date = s.date_day and a.branch_id = s.branch_id and a.channel = s.channel
left join {{ ref('dim_branch') }} b on b.branch_id = s.branch_id
