with

source as (
    select *
    from {{ source('reference', 'branch_channels') }}
)

, renamed as (
    select
        branch_id
        , channel_id
    from source
)

select * from renamed
