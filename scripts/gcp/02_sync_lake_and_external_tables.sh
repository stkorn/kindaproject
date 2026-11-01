#!/usr/bin/env bash
# (1) sync bronze จาก local → GCS   (2) สร้าง BigQuery external tables (hive partitioned ตาม dt) ให้ dbt source อ่าน
# ใช้:  GCP_PROJECT=my-proj ./scripts/gcp/02_sync_lake_and_external_tables.sh
#
# ทำไมใช้ external table ไม่ load เข้า native table?
#   - ไม่มีขั้นตอน load → ไฟล์ใหม่จาก Spark โผล่ใน BigQuery ทันที
#   - ข้อมูลเล็ก (ไม่กี่ร้อย MB) ค่า scan แทบ 0
#   - แต่ external table ช้ากว่า native และ query ไม่ cache → ใน dbt เราจึง materialize staging เป็น view
#     แล้ว marts เป็น native table (partitioned) → BI query เร็ว   [production swap: โหลดเข้า native + partition expiration]
set -euo pipefail
: "${GCP_PROJECT:?ต้องตั้ง GCP_PROJECT}"
BUCKET="${KINDA_GCS_BUCKET:-kinda-lake-${GCP_PROJECT}}"
LOCAL_LAKE="${KINDA_LOCAL_LAKE:-./data/lake}"
REGION="${GCP_REGION:-asia-southeast1}"

if [ -d "${LOCAL_LAKE}/bronze" ]; then
  echo "▶ sync ${LOCAL_LAKE}/bronze → gs://${BUCKET}/bronze"
  gcloud storage rsync --recursive "${LOCAL_LAKE}/bronze" "gs://${BUCKET}/bronze"
fi

echo "▶ external tables ใน ${GCP_PROJECT}:kinda_bronze"
for t in orders order_items order_status_events branch_daily_costs platform_settlements platform_settlement_lines hq_supply_invoices; do
  cat > /tmp/extdef_${t}.json <<EOF
{
  "sourceFormat": "PARQUET",
  "sourceUris": ["gs://${BUCKET}/bronze/${t}/*"],
  "hivePartitioningOptions": {
    "mode": "AUTO",
    "sourceUriPrefix": "gs://${BUCKET}/bronze/${t}",
    "requirePartitionFilter": false
  },
  "parquetOptions": { "enableListInference": true }
}
EOF
  bq rm -f -t "${GCP_PROJECT}:kinda_bronze.${t}" 2>/dev/null || true
  bq --location="${REGION}" mk --table --external_table_definition=/tmp/extdef_${t}.json "${GCP_PROJECT}:kinda_bronze.${t}"
  echo "  ✓ kinda_bronze.${t}"
done

echo "▶ ทดสอบ query"
bq --location="${REGION}" query --use_legacy_sql=false --format=pretty \
  "select dt, count(*) orders, round(sum(net_amount_thb)) revenue from \`${GCP_PROJECT}.kinda_bronze.orders\` group by dt order by dt desc limit 5"

echo "✅ done. ต่อไป:  cd dbt/kinda_finance && GCP_PROJECT=${GCP_PROJECT} dbt build --target dev_bq"
