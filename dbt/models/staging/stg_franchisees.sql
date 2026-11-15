with

source as (
    select *
    from {{ source('reference', 'franchisees') }}
)

, renamed as (
    select
        franchisee_id
        , franchisee_name
        , royalty_rate
    from source
)

select * from renamed
