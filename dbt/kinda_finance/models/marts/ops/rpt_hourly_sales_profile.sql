-- โปรไฟล์ยอดขายรายชั่วโมง × วันในสัปดาห์ (เฉลี่ยต่อวัน) — ใช้จัดตารางพนักงานและเวลาอบขนมปัง
with per_day as (
    select
        branch_id, channel, order_date, order_hour,
        count(*)                      as orders,
        sum(revenue_incl_vat_thb)     as revenue_incl_vat_thb
    from {{ ref('fct_orders') }}
    where is_revenue_recognized
    group by 1, 2, 3, 4
),

days as (
    select branch_id, {{ iso_dow('order_date') }} as iso_dow, count(distinct order_date) as n_days
    from {{ ref('fct_orders') }}
    group by 1, 2
)

select
    p.branch_id,
    p.channel,
    {{ iso_dow('p.order_date') }}                          as iso_day_of_week,
    p.order_hour,
    round({{ safe_divide('sum(p.orders)', 'max(d.n_days)') }}, 1)            as avg_orders_per_hour,
    round({{ safe_divide('sum(p.revenue_incl_vat_thb)', 'max(d.n_days)') }}, 0) as avg_revenue_per_hour_thb
from per_day p
join days d on d.branch_id = p.branch_id and d.iso_dow = {{ iso_dow('p.order_date') }}
group by 1, 2, 3, 4
