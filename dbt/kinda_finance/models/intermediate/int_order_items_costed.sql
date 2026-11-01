-- ใส่ต้นทุนและราคาตาม master ให้ทุกบรรทัดสินค้า
-- จุดฝึก: join SCD2 ด้วยช่วงวัน (ไม่ใช่ equality join) และตรวจราคาที่ POS ขายเทียบกับ master
with items as (
    select i.*, o.order_date, o.branch_id
    from {{ ref('stg_pos__order_items') }} i
    join {{ ref('stg_pos__orders') }} o on o.order_id = i.order_id
)

select
    i.order_id,
    i.line_no,
    i.branch_id,
    i.order_date,
    i.product_id,
    p.product_name,
    p.category,
    p.subcategory,
    i.qty,
    i.unit_price_thb                                        as pos_unit_price_thb,
    ph.price_thb                                            as catalog_unit_price_thb,
    i.line_gross_thb,
    p.unit_cost_thb,
    cast(p.unit_cost_thb * i.qty as {{ dbt.type_numeric() }}) as line_cogs_thb,
    case
        when ph.price_thb is null then 'no_catalog_price'
        when abs(i.unit_price_thb - ph.price_thb) > 0.01 then 'price_mismatch'
        else 'ok'
    end                                                     as price_check
from items i
left join {{ ref('dim_product') }} p on p.product_id = i.product_id
left join {{ ref('dim_product_price_history') }} ph
    on ph.product_id = i.product_id
   and i.order_date >= ph.valid_from
   and i.order_date <  ph.valid_to
