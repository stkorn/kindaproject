-- SCD Type 2 ของราคาสินค้า: แต่ละแถวบอกว่าราคานี้ใช้ช่วงไหน (valid_from ≤ วันขาย < valid_to)
-- ใช้ตรวจว่า POS ขายราคาถูกต้องตาม master ณ วันนั้นหรือไม่
select
    product_id,
    cast(effective_from as date)                                         as valid_from,
    coalesce(
        lead(cast(effective_from as date)) over (partition by product_id order by effective_from),
        cast('9999-12-31' as date)
    )                                                                    as valid_to,
    cast(price_thb as {{ dbt.type_numeric() }})                          as price_thb,
    lead(effective_from) over (partition by product_id order by effective_from) is null as is_current
from {{ ref('seed_product_prices') }}
