-- ปฏิทิน: ใช้ทำ date spine เพื่อให้วันที่ไม่มียอดขาย (ร้านปิด) ยังโผล่เป็น 0 ในรายงาน
with spine as (
    {{ dbt_utils.date_spine(
        datepart="day",
        start_date="cast('" ~ var('history_start_date') ~ "' as date)",
        end_date="cast('2027-12-31' as date)"
    ) }}
)
select
    cast(date_day as date)                      as date_day,
    {{ month_start('cast(date_day as date)') }} as month_start,
    {{ format_month('cast(date_day as date)') }} as year_month,
    extract(year from date_day)                 as year,
    extract(month from date_day)                as month,
    extract(day from date_day)                  as day_of_month,
    {{ iso_dow('cast(date_day as date)') }}     as iso_day_of_week,
    {{ iso_dow('cast(date_day as date)') }} >= 6 as is_weekend
from spine
