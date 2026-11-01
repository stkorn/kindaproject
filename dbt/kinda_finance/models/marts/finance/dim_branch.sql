-- มิติสาขา: รวมข้อมูลแฟรนไชส์และเงื่อนไขสัญญาปัจจุบันไว้ในแถวเดียว (denormalized เพื่อให้ BI ใช้ง่าย)
select
    b.branch_id,
    b.branch_name,
    b.province,
    b.region,
    b.ownership,
    b.ownership = 'FRANCHISE'                       as is_franchise,
    nullif(b.franchisee_id, '')                     as franchisee_id,
    f.franchisee_name,
    b.opened_date,
    b.monthly_rent_thb,
    b.staff_count,
    t.royalty_pct,
    t.marketing_fee_pct,
    t.min_royalty_thb,
    t.payment_due_day,
    t.contract_start,
    t.contract_end
from {{ ref('seed_branches') }} b
left join {{ ref('seed_franchisees') }} f on f.franchisee_id = b.franchisee_id
left join {{ ref('seed_franchise_terms') }} t on t.branch_id = b.branch_id
