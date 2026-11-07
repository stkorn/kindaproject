with

source as (
    select * from {{ source('bronze', 'orders') }}
)

, renamed as (
    select
        order_id
        , branch_id
        , order_time
        , channel_id
        , total_price_incl_vat_thb
        , platform_order_ref
        , status
        , order_date
    from source
)

select * from renamed
