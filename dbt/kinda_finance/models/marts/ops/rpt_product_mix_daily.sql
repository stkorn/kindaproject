-- สินค้าขายดีรายวัน × สาขา — ใช้วางแผนผลิตขนมปังตอนเช้า (ลดของเหลือ)
select
    i.order_date                              as sales_date,
    i.branch_id,
    i.product_id,
    i.product_name,
    i.category,
    i.subcategory,
    o.channel,
    sum(i.qty)                                as qty_sold,
    sum(i.line_gross_thb)                     as gross_sales_thb,
    sum(i.line_cogs_thb)                      as cogs_thb,
    sum(case when i.price_check <> 'ok' then 1 else 0 end) as price_issue_lines
from {{ ref('int_order_items_costed') }} i
join {{ ref('fct_orders') }} o on o.order_id = i.order_id
where o.is_revenue_recognized
group by 1, 2, 3, 4, 5, 6, 7
