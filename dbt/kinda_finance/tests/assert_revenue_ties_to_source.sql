-- Singular test: รายได้รวมใน fct_sales_daily ต้องเท่ากับที่คำนวณตรงจาก staging (ไม่มีบิลหายหรือนับซ้ำระหว่างทาง)
-- ถ้า query คืนแถว = test fail
with from_mart as (
    select sum(revenue_incl_vat_thb) as v from {{ ref('fct_sales_daily') }}
),
from_source as (
    select sum(o.gross_amount_thb - o.merchant_funded_discount_thb) as v
    from {{ ref('stg_pos__orders') }} o
    join {{ ref('int_order_final_status') }} s on s.order_id = o.order_id
    where s.final_status = 'completed'
)
select m.v as mart_total, s.v as source_total, abs(m.v - s.v) as diff
from from_mart m cross join from_source s
where abs(m.v - s.v) > 1.0
