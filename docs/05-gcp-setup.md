# 05 — GCP Setup ภายในงบ < $50/เดือน

## ประมาณการค่าใช้จ่าย (asia-southeast1, พ.ย. 2026)

| รายการ | ใช้ | ค่าใช้จ่าย/เดือน |
|---|---|---|
| BigQuery storage | ~500 MB (bronze external ไม่คิด, marts native) | $0 (free 10 GB) |
| BigQuery query | dbt รายวัน ~5–20 GB scan/วัน ≈ 300–600 GB/เดือน | $0 (free 1 TB) — **ระวัง** `--full-refresh` บ่อยๆ |
| GCS | bronze 12 เดือน ~150 MB + checkpoints | $0 (free 5 GB) |
| Compute Engine e2-standard-2 **Spot** | เปิด 8 ชม./วัน | ≈ $5 |
| — ถ้าเปิด 24/7 | | ≈ $15 |
| Persistent disk 50 GB pd-balanced | | ≈ $5 |
| External IP (ephemeral ขณะ VM เปิด) | | ≈ $2–3 |
| Looker Studio | | $0 |
| **รวม** | | **≈ $12–25** |

ตัวที่จะทำให้งบแตก: Cloud Composer (~$300+), Dataproc cluster ค้างไว้, Confluent Cloud เกิน free credit, BigQuery query เกิน 1 TB

### Guard rails ที่ใส่ไว้แล้ว
- `01_setup_project.sh` สร้าง budget alert ที่ $20 / $40 / $50
- `profiles.yml` ตั้ง `maximum_bytes_billed` 2 GB (dev) / 5 GB (prod) ต่อ query
- VM เป็น Spot + `--instance-termination-action=STOP` → preempt แล้วไม่คิดเงิน
- GCS lifecycle ลบ `_checkpoints/` เก่า 30 วัน

## ขั้นตอน

```bash
gcloud auth login && gcloud auth application-default login
export GCP_PROJECT=<your-project>          # หรือใส่ใน .env

make gcp-setup       # 1. APIs, bucket, datasets, SA (+key ที่ secrets/dbt-sa.json), budget
make gcp-sync        # 2. rsync bronze → GCS, สร้าง external tables, ทดสอบ query
make gcp-dbt         # 3. dbt build --target dev_bq  → dataset kinda_dev_<user>
make vm-create       # 4. Spot VM + firewall เฉพาะ IP คุณ
make vm-ssh          #    → cd /opt/kinda && sudo make up-sim && sudo make stream-bronze
make vm-stop         # 5. ปิดเมื่อเลิกใช้ (สำคัญที่สุด!)
```

### บน VM: โหมด cloud
`.env` ที่ startup script สร้าง: `DBT_TARGET=prod_bq`, `GCP_PROJECT=…` และ Airflow/dbt ใช้ **service account ที่ติดกับ VM**
(`--scopes=cloud-platform`) → ไม่มี key file บนเครื่อง ซึ่งเป็น best practice
ตั้ง `KINDA_LAKE_ROOT=gs://kinda-lake-<project>` ใน `.env` เพื่อให้ Spark/derive เขียนตรงไป GCS (ต้องมี gcs-connector jar — `common.py` ใส่ไว้ใน `spark.jars.packages` แล้ว)

### dbt targets
| target | ใช้โดย | dataset | auth |
|---|---|---|---|
| `dev_duckdb` | เครื่องคุณ | DuckDB ไฟล์ | — |
| `dev_bq` | เครื่องคุณ | `kinda_dev_<user>` (หมดอายุ 7 วัน) | `gcloud auth application-default login` |
| `prod_bq` | Airflow บน VM | `kinda_staging/intermediate/marts` | VM service account หรือ key file |

### BigQuery external tables กับ hive partition
`02_sync…sh` สร้าง external table แบบ `hivePartitioningOptions.mode=AUTO` → BigQuery อ่าน `dt=YYYY-MM-DD` จาก path เป็นคอลัมน์ `dt`
dbt staging ทำ `cast(dt as date)` เหมือนกันทั้ง DuckDB และ BigQuery

### ถ้าไม่อยากรัน Kafka/Spark บน VM เลย (ประหยัดสุด ≈ $0)
รัน docker compose ที่ Mac ตามเดิม แต่ตั้ง `KINDA_LAKE_ROOT=gs://…` และ `DBT_TARGET=dev_bq`
→ Spark บนเครื่องเขียนตรงไป GCS, dbt ทำงานบน BigQuery, Airflow บนเครื่อง — เป็น "hybrid" ที่ใช้ฝึกได้ครบและไม่มีค่า VM

## Clean up ทั้งหมด
```bash
gcloud compute instances delete kinda-platform --zone asia-southeast1-b
gcloud storage rm -r gs://kinda-lake-$GCP_PROJECT
for ds in kinda_bronze kinda_staging kinda_intermediate kinda_marts kinda_seeds kinda_hot kinda_dev_$USER; do bq rm -r -f -d $GCP_PROJECT:$ds; done
gcloud iam service-accounts delete kinda-platform@$GCP_PROJECT.iam.gserviceaccount.com
```
