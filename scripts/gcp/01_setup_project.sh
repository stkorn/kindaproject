#!/usr/bin/env bash
# ตั้งค่า GCP project ครั้งแรก: เปิด API, สร้าง bucket (data lake), BigQuery datasets, service account สำหรับ Airflow/dbt
# ใช้:  GCP_PROJECT=my-proj ./scripts/gcp/01_setup_project.sh
# ค่าใช้จ่าย: ทุกอย่างในสคริปต์นี้อยู่ใน free tier (GCS 5GB, BigQuery 10GB storage + 1TB query/เดือน)
set -euo pipefail

: "${GCP_PROJECT:?ต้องตั้ง GCP_PROJECT}"
REGION="${GCP_REGION:-asia-southeast1}"
BUCKET="${KINDA_GCS_BUCKET:-kinda-lake-${GCP_PROJECT}}"
SA_NAME="kinda-platform"
SA_EMAIL="${SA_NAME}@${GCP_PROJECT}.iam.gserviceaccount.com"

echo "▶ project=${GCP_PROJECT} region=${REGION} bucket=gs://${BUCKET}"
gcloud config set project "${GCP_PROJECT}"

echo "▶ enable APIs"
gcloud services enable compute.googleapis.com storage.googleapis.com bigquery.googleapis.com \
  iam.googleapis.com logging.googleapis.com monitoring.googleapis.com

echo "▶ GCS bucket (data lake) — uniform access, lifecycle ลบ _checkpoints เก่า"
gcloud storage buckets create "gs://${BUCKET}" --location="${REGION}" --uniform-bucket-level-access 2>/dev/null || echo "  bucket exists"
cat > /tmp/lifecycle.json <<'EOF'
{"rule":[{"action":{"type":"Delete"},"condition":{"age":30,"matchesPrefix":["_checkpoints/","_compact_tmp/"]}}]}
EOF
gcloud storage buckets update "gs://${BUCKET}" --lifecycle-file=/tmp/lifecycle.json

echo "▶ BigQuery datasets"
for ds in kinda_bronze kinda_staging kinda_intermediate kinda_marts kinda_seeds kinda_hot; do
  bq --location="${REGION}" mk --dataset --description "Kinda data platform: ${ds}" "${GCP_PROJECT}:${ds}" 2>/dev/null || echo "  ${ds} exists"
done
# dev dataset ของแต่ละคน (dbt target dev_bq) — ตั้ง default expiration 7 วัน จะได้ไม่รก
bq --location="${REGION}" mk --dataset --default_table_expiration 604800 "${GCP_PROJECT}:kinda_dev_${USER}" 2>/dev/null || true

echo "▶ Service account สำหรับ Airflow / dbt / Spark บน VM"
gcloud iam service-accounts create "${SA_NAME}" --display-name="Kinda data platform" 2>/dev/null || echo "  SA exists"
for role in roles/bigquery.dataEditor roles/bigquery.jobUser roles/storage.objectAdmin roles/logging.logWriter roles/monitoring.metricWriter; do
  gcloud projects add-iam-policy-binding "${GCP_PROJECT}" --member="serviceAccount:${SA_EMAIL}" --role="${role}" --quiet >/dev/null
done
mkdir -p secrets
if [ ! -f secrets/dbt-sa.json ]; then
  gcloud iam service-accounts keys create secrets/dbt-sa.json --iam-account="${SA_EMAIL}"
  echo "  key → secrets/dbt-sa.json (gitignored; อย่า commit)"
fi

echo "▶ Budget alert (แจ้งเตือนที่ \$20 และ \$40) — ต้องมี billing account"
BILLING=$(gcloud billing projects describe "${GCP_PROJECT}" --format='value(billingAccountName)' 2>/dev/null || true)
if [ -n "${BILLING}" ]; then
  gcloud billing budgets create --billing-account="${BILLING#billingAccounts/}" --display-name="kinda-monthly-50" \
    --budget-amount=50USD --threshold-rule=percent=0.4 --threshold-rule=percent=0.8 --threshold-rule=percent=1.0 \
    --filter-projects="projects/${GCP_PROJECT}" 2>/dev/null || echo "  budget exists / ไม่มีสิทธิ์"
fi

echo "✅ done. ต่อไป: ./scripts/gcp/02_sync_lake_and_external_tables.sh"
