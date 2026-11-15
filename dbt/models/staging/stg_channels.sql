with

source as (
    select *
    from {{ source('reference', 'channels') }}
)

-- ไม่ cast: Parquet มีชนิดติดมาแล้ว ให้ contract ใน yml เป็นคนตรวจ (cast จะซ่อนชนิดที่ผิดจากต้นทาง)
, renamed as (
    select
        channel_id
        , channel_name
        , gp_rate
        , settlement_type
        , settlement_days
        , settlement_weekday
    from source
)

select * from renamed
