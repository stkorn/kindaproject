with

source as (
    select * from {{ source('bronze', 'order_items') }}
)

, renamed as (
    select
        order_id
        , line_no
        , menu_id
        , quantity
        , unit_price_incl_vat_thb
        , order_date
    from source
)

select * from renamed
