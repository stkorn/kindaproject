#!/usr/bin/env bash
# สร้าง VM ตัวเดียว (Spot) รัน docker compose ทั้ง stack: Kafka + Spark + Airflow + producer
# ใช้:  GCP_PROJECT=my-proj ./scripts/gcp/03_deploy_vm.sh
#
# ค่าใช้จ่าย (asia-southeast1, พ.ย. 2026 โดยประมาณ):
#   e2-standard-2 Spot (2 vCPU / 8GB)  ≈ $0.02/ชม → เปิด 8 ชม/วัน × 30 วัน ≈ $5   | เปิด 24/7 ≈ $15
#   e2-standard-4 Spot (4 vCPU / 16GB) ≈ $0.04/ชม → 24/7 ≈ $30  ← ถ้าจะรัน Spark worker ใหญ่ขึ้น
#   disk 50GB pd-balanced ≈ $5/เดือน
# Spot VM ถูก preempt ได้ทุกเมื่อ (เหมาะ dev/learning) → ใช้ `make vm-stop/vm-start` ปิดตอนไม่ใช้
set -euo pipefail
: "${GCP_PROJECT:?ต้องตั้ง GCP_PROJECT}"
ZONE="${GCP_ZONE:-asia-southeast1-b}"
VM="${KINDA_VM_NAME:-kinda-platform}"
MACHINE="${KINDA_VM_TYPE:-e2-standard-2}"
SA_EMAIL="kinda-platform@${GCP_PROJECT}.iam.gserviceaccount.com"
BUCKET="${KINDA_GCS_BUCKET:-kinda-lake-${GCP_PROJECT}}"
REPO_URL="${KINDA_REPO_URL:-}"   # ถ้ามี git remote ให้ใส่ จะ clone อัตโนมัติ; ไม่มีก็ rsync โค้ดขึ้นเองด้วย gcloud compute scp

cat > /tmp/kinda-startup.sh <<EOF
#!/bin/bash
set -e
if ! command -v docker >/dev/null; then
  apt-get update && apt-get install -y ca-certificates curl git make
  install -m 0755 -d /etc/apt/keyrings
  curl -fsSL https://download.docker.com/linux/debian/gpg -o /etc/apt/keyrings/docker.asc
  echo "deb [arch=\$(dpkg --print-architecture) signed-by=/etc/apt/keyrings/docker.asc] https://download.docker.com/linux/debian \$(. /etc/os-release && echo \$VERSION_CODENAME) stable" > /etc/apt/sources.list.d/docker.list
  apt-get update && apt-get install -y docker-ce docker-ce-cli containerd.io docker-compose-plugin
fi
mkdir -p /opt/kinda && cd /opt/kinda
if [ -n "${REPO_URL}" ] && [ ! -d .git ]; then git clone "${REPO_URL}" . ; fi
# .env สำหรับ cloud mode: dbt ชี้ BigQuery, lake ชี้ GCS
cat > .env <<ENV
DBT_TARGET=prod_bq
GCP_PROJECT=${GCP_PROJECT}
KINDA_GCS_BUCKET=${BUCKET}
AIRFLOW_UID=50000
AIRFLOW_SECRET_KEY=\$(openssl rand -hex 24)
ENV
# VM ใช้ attached service account → ไม่ต้องมี key file; ตั้ง GOOGLE_APPLICATION_CREDENTIALS ว่าง
echo "startup done" > /opt/kinda/.startup-ok
EOF

echo "▶ create Spot VM ${VM} (${MACHINE}) in ${ZONE}"
gcloud compute instances create "${VM}" --project="${GCP_PROJECT}" --zone="${ZONE}" \
  --machine-type="${MACHINE}" --provisioning-model=SPOT --instance-termination-action=STOP \
  --image-family=debian-12 --image-project=debian-cloud --boot-disk-size=50GB --boot-disk-type=pd-balanced \
  --service-account="${SA_EMAIL}" --scopes=cloud-platform \
  --metadata-from-file=startup-script=/tmp/kinda-startup.sh \
  --tags=kinda-platform 2>/dev/null || echo "  VM exists"

echo "▶ firewall: อนุญาตเฉพาะ IP ของคุณเข้า UI (Airflow 8082, Kafka UI 8080, Spark 8081)"
MYIP=$(curl -s https://ifconfig.me || echo "0.0.0.0")
gcloud compute firewall-rules create kinda-ui --allow=tcp:8080-8082 --source-ranges="${MYIP}/32" --target-tags=kinda-platform 2>/dev/null \
  || gcloud compute firewall-rules update kinda-ui --source-ranges="${MYIP}/32"

cat <<EOF

✅ VM พร้อม — ขั้นต่อไป:
  1. (ถ้าไม่ได้ใส่ REPO_URL) อัปโหลดโค้ด:  gcloud compute scp --recurse . ${VM}:/opt/kinda --zone ${ZONE} --exclude='data|.venv|airflow/logs'
  2. SSH:  gcloud compute ssh ${VM} --zone ${ZONE}
  3. ใน VM:  cd /opt/kinda && sudo make up-sim && sudo make stream-bronze
  4. เปิด Airflow:  http://\$(gcloud compute instances describe ${VM} --zone ${ZONE} --format='value(networkInterfaces[0].accessConfigs[0].natIP)'):8082
  5. ปิดเมื่อไม่ใช้:  gcloud compute instances stop ${VM} --zone ${ZONE}
EOF
