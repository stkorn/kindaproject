-- Singular test: operating_profit ต้อง = revenue − ทุกบรรทัดต้นทุน (กันคนแก้สูตรแล้วลืมบรรทัด)
select *
from {{ ref('fct_branch_pnl_monthly') }}
where abs(
    operating_profit_thb
    - (revenue_ex_vat_thb - cogs_actual_thb - platform_commission_thb - payment_fee_thb
       - labor_thb - rent_thb - utilities_thb - royalty_thb - marketing_fee_thb)
) > 0.01
