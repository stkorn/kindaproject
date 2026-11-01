{{ config(materialized='view') }}

select
    invoice_id,
    branch_id,
    franchisee_id,
    cast(invoice_date as date)                               as invoice_date,
    period_month,
    cast(amount_before_vat_thb as {{ dbt.type_numeric() }})  as amount_before_vat_thb,
    cast(vat_thb as {{ dbt.type_numeric() }})                as vat_thb,
    cast(amount_total_thb as {{ dbt.type_numeric() }})       as amount_total_thb,
    cast(due_date as date)                                   as due_date,
    status
from {{ source('bronze', 'hq_supply_invoices') }}
