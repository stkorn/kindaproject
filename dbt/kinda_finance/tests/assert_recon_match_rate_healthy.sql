-- Data quality gate: อัตรา match ของ reconciliation รายเดือน/platform ต้องไม่ต่ำกว่า 96% (เฉพาะกลุ่มที่มีออเดอร์ ≥ 200 เพื่อตัด small-sample noise)
-- (noise ที่จำลองไว้ ~1.4% ถ้าต่ำกว่านี้แปลว่า logic พัง หรือ platform มีปัญหาจริง)
select year_month, platform_id, branch_id, match_rate, orders_total
from {{ ref('rpt_delivery_recon_summary') }}
where orders_total >= 200
  and match_rate < 0.96
