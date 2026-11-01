{#- BigQuery: partition ตามวัน + cluster เพื่อลดค่า scan  |  DuckDB (dev): ไม่มี concept partition ใน table ธรรมดา -#}
{{
    config(
        materialized = 'incremental',
        unique_key = 'order_id',
        incremental_strategy = 'merge' if target.type == 'bigquery' else 'delete+insert',
        partition_by = { 'field': 'order_date', 'data_type': 'date', 'granularity': 'day' } if target.type == 'bigquery' else none,
        cluster_by = ['branch_id', 'channel'] if target.type == 'bigquery' else none,
        on_schema_change = 'append_new_columns'
    )
}}

-- ตารางข้อเท็จจริงระดับ "บิล" — ทุกตัวเลขการเงินถูกคำนวณที่นี่ครั้งเดียว แล้ว mart อื่น aggregate ต่อ
--
-- นิยามรายได้ (สำคัญมาก ต้องตกลงกับฝ่ายบัญชี):
--   gross_amount           ราคาป้าย × จำนวน (รวม VAT เพราะราคาเมนูไทยรวม VAT แล้ว)
--   merchant_funded_disc   ส่วนลดที่ร้านออกเอง (ลดรายได้)
--   platform_funded_disc   ส่วนลดที่ platform ออก (ไม่กระทบรายได้ร้าน ลูกค้าจ่ายน้อยลงแต่ platform จ่ายให้ร้านเต็ม)
--   revenue_incl_vat       = gross − merchant_funded_disc        → เงินที่ร้าน "มีสิทธิ์ได้รับ"
--   revenue_ex_vat         = revenue_incl_vat / 1.07             → รายได้ทางบัญชี
--   platform_commission    = revenue_incl_vat × GP%              → ค่าใช้จ่ายขาย (delivery เท่านั้น)
--   expected_payout        = revenue_incl_vat − commission − VAT ของ commission  → ใช้ reconcile กับ settlement
--
-- บิลที่ voided/cancelled ยังอยู่ในตาราง (เพื่อวิเคราะห์อัตรายกเลิก) แต่ is_revenue_recognized = false
with orders as (
    select * from {{ ref('stg_pos__orders') }}
    {% if is_incremental() %}
    -- re-process ย้อนหลัง N วัน เผื่อ status event มาช้า (บิลเดิมจะถูก merge ทับด้วย unique_key)
    where partition_date >= {{ add_days('(select max(order_date) from ' ~ this ~ ')', -var('incremental_lookback_days')) }}
    {% endif %}
),

status as (
    select * from {{ ref('int_order_final_status') }}
),

items as (
    select
        order_id,
        sum(qty)                                                 as item_qty,
        sum(line_cogs_thb)                                       as cogs_theoretical_thb,
        sum(case when category = 'bread' then line_gross_thb else 0 end) as bread_gross_thb,
        sum(case when category = 'drink' then line_gross_thb else 0 end) as drink_gross_thb,
        sum(case when price_check <> 'ok' then 1 else 0 end)     as price_issue_lines
    from {{ ref('int_order_items_costed') }}
    group by order_id
),

platforms as (
    select * from {{ ref('seed_delivery_platforms') }}
),

final as (
    select
        o.order_id,
        o.branch_id,
        o.order_date,
        o.order_ts,
        {{ hour_of('o.order_ts') }}                                   as order_hour,
        o.channel,
        o.sub_channel,
        o.platform_id,
        o.platform_order_ref,
        o.promo_code,
        o.payment_method,
        o.source_system,

        coalesce(s.final_status, 'open')                              as final_status,
        s.final_status_ts,
        s.final_status_reason,
        s.completed_ts,
        s.prep_minutes,
        coalesce(s.final_status, 'open') = 'completed'                as is_revenue_recognized,

        coalesce(i.item_qty, o.item_count)                            as item_qty,
        o.gross_amount_thb,
        o.discount_amount_thb                                         as total_discount_thb,
        o.merchant_funded_discount_thb,
        o.platform_funded_discount_thb,
        o.customer_paid_thb,

        -- รายได้
        o.gross_amount_thb - o.merchant_funded_discount_thb           as revenue_incl_vat_thb,
        round((o.gross_amount_thb - o.merchant_funded_discount_thb) / (1 + {{ var('vat_rate') }}), 2)
                                                                      as revenue_ex_vat_thb,
        round((o.gross_amount_thb - o.merchant_funded_discount_thb)
              - (o.gross_amount_thb - o.merchant_funded_discount_thb) / (1 + {{ var('vat_rate') }}), 2)
                                                                      as output_vat_thb,

        -- ต้นทุนขายทางทฤษฎี (จาก BOM) และสัดส่วนสินค้า
        coalesce(i.cogs_theoretical_thb, 0)                           as cogs_theoretical_thb,
        coalesce(i.bread_gross_thb, 0)                                as bread_gross_thb,
        coalesce(i.drink_gross_thb, 0)                                as drink_gross_thb,
        coalesce(i.price_issue_lines, 0)                              as price_issue_lines,

        -- ค่าใช้จ่ายช่องทาง
        case when o.channel = 'delivery'
             then round((o.gross_amount_thb - o.merchant_funded_discount_thb) * p.gp_pct, 2) else 0 end
                                                                      as platform_commission_thb,
        case when o.channel = 'delivery'
             then round((o.gross_amount_thb - o.merchant_funded_discount_thb) * p.gp_pct * p.gp_vat_pct, 2) else 0 end
                                                                      as platform_commission_vat_thb,
        o.payment_fee_thb,

        -- เงินที่คาดว่า platform จะโอนให้ (ใช้ reconcile)
        case when o.channel = 'delivery'
             then round((o.gross_amount_thb - o.merchant_funded_discount_thb) * (1 - p.gp_pct * (1 + p.gp_vat_pct)), 2) end
                                                                      as expected_platform_payout_thb,

        o.partition_date
    from orders o
    left join status s     on s.order_id = o.order_id
    left join items i      on i.order_id = o.order_id
    left join platforms p  on p.platform_id = o.platform_id
)

select
    *,
    -- กำไรส่วนเกินระดับบิล (ก่อนค่าใช้จ่ายคงที่ของสาขา)
    revenue_ex_vat_thb - cogs_theoretical_thb - platform_commission_thb - payment_fee_thb as contribution_margin_thb
from final
