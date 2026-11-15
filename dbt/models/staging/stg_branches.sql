with

source as (
    select * from {{ source('reference', 'branches') }}
)

, renamed as (
    select
        branch_id
        , branch_name
        , city_id
        , franchisee_id
    from source
)

select * from renamed
