with

source as (
    select *
    from {{ source('reference', 'cities') }}
)

, renamed as (
    select
        city_id
        , city_name
        , region
    from source
)

select * from renamed
