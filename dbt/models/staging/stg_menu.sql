with

source as (
    select *
    from {{ source('reference', 'menu') }}
)

, renamed as (
    select
        menu_id
        , menu_name
        , price_incl_vat_thb
        , cost_thb
    from source
)

select * from renamed
