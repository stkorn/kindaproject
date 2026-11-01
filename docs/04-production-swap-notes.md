# 04 — Production Swap Notes

ทุก component ในโปรเจคถูกเลือกเพื่อ **เรียนรู้** และ **อยู่ในงบ < $50/เดือน** ตารางนี้บอกว่าถ้าเอาไปใช้กับร้านจริง
หรือ scale ไป 50–500 สาขา จะเปลี่ยนเป็นอะไร ทำไม และ "เมื่อไร" ควรเปลี่ยน — เป็นคำถามสัมภาษณ์ที่พบบ่อยมาก

| ชั้น | ในโปรเจค | ใช้จริง (ร้าน 5 สาขา) | ใช้จริง (50–500 สาขา) | เปลี่ยนเมื่อ |
|---|---|---|---|---|
| **POS source** | Python simulator → Kafka | Cloud POS (Loyverse/FoodStory/Ocha) **webhook → Cloud Run → Pub/Sub** | เหมือนกัน + Schema Registry | วันแรกที่ใช้จริง — ไม่มีใครรัน Kafka เองเพื่อ 1 event/นาที |
| **Message bus** | Kafka KRaft 1 node บน VM | **Pub/Sub** (serverless, $0 ที่ volume นี้) | Pub/Sub หรือ Confluent Cloud ถ้าต้อง Kafka API (ecosystem/ksqlDB) | Kafka self-hosted คุ้มเมื่อ > ~10 MB/s หรือต้อง exactly-once ข้ามระบบ |
| **Streaming compute** | Spark Structured Streaming บน VM | **BigQuery subscription** ของ Pub/Sub (เขียนตรง ไม่ต้องมี compute) หรือ Dataflow template | Dataflow (Beam) autoscaling | Spark เหมาะเมื่อ logic ซับซ้อน/ต้องใช้ ML lib; ที่ขนาดนี้ไม่ต้องมี compute เลย |
| **Lake format** | Parquet เปล่า + hive partition | Parquet + **BigLake** tables | **Iceberg** (BigLake managed) หรือ Delta — มี ACID, time travel, compaction อัตโนมัติ | เมื่อมี concurrent writer หรือต้อง delete/update แถว (GDPR, แก้บิล) |
| **Small files** | `compact_bronze.py` รายวัน | Iceberg compaction | Iceberg | ทันทีที่ใช้ Iceberg |
| **Warehouse** | DuckDB (dev) / BigQuery | BigQuery | BigQuery (+ reservations เมื่อ > $1k/เดือน) | ไม่ต้องเปลี่ยน — BigQuery scale ได้ถึงระดับ PB |
| **Transform** | dbt Core รันใน Airflow | dbt Core ใน Airflow / dbt Cloud (free dev seat) | dbt Cloud หรือ Dataform (GCP-native) | dbt Cloud เมื่อทีม > 3 คน ต้องการ IDE/CI/docs hosting |
| **Orchestrator** | Airflow 3 บน VM (docker) | **Cloud Scheduler + Cloud Run jobs** (ถูกกว่า Airflow มากสำหรับ 3 DAGs) | **Cloud Composer 3** หรือ Astronomer | Airflow คุ้มเมื่อมี > 20 DAGs หรือ dependency ซับซ้อนข้ามทีม |
| **Serving** | Looker Studio / DuckDB | Looker Studio (ฟรี) | Looker / Metabase Enterprise | ต้องมี row-level security ให้แฟรนไชส์เห็นแค่สาขาตัวเอง |
| **Secrets** | `.env` + `secrets/*.json` | **Secret Manager** + VM service account (ไม่มี key file) | Secret Manager + Workload Identity | ก่อน deploy จริงเสมอ |
| **Infra** | shell scripts (`scripts/gcp/`) | **Terraform** | Terraform + CI | เมื่อมี > 1 environment |
| **Data quality** | dbt tests + singular tests | dbt tests + **Elementary** / re_data (anomaly) | + Dataplex data quality | เมื่อ test fail บ่อยจน alert fatigue |
| **Catalog/lineage** | dbt docs | dbt docs | **Dataplex** / DataHub | เมื่อมี > 100 models หรือหลายทีม |
| **Alerting** | Airflow task fail + print | Slack webhook / LINE Notify จาก `on_failure_callback` | PagerDuty + SLO | ทันทีที่มีคนรอใช้ข้อมูลตอนเช้า |
| **Cost control** | budget alert $20/$40 | + `maximum_bytes_billed` ใน dbt (มีแล้ว) | + BigQuery reservations, partition expiration | ตั้งแต่วันแรก (มีแล้ว) |

## Architecture ที่ "ควรใช้จริง" สำหรับร้าน 5 สาขา (ประมาณ $0–5/เดือน)

```
Cloud POS webhook ─► Cloud Run (validate, sign) ─► Pub/Sub ─► BigQuery subscription ─► bronze (native table)
                                                                                           │
Grab/LINE MAN CSV ─► GCS landing ─► Cloud Run job (load) ───────────────────────────────────┤
                                                                                           ▼
                                      Cloud Scheduler (01:30) ─► Cloud Run job: dbt build ─► marts ─► Looker Studio
```
สิ่งที่ **ไม่เปลี่ยน** ระหว่างโปรเจคนี้กับของจริง: data model, นิยามการเงิน, dbt models, tests, reconciliation logic —
นั่นคือสิ่งที่มีค่าที่สุดที่คุณสร้างใน repo นี้ เครื่องมือรอบๆ เปลี่ยนได้เสมอ

## สิ่งที่โปรเจคนี้ยังข้าม (ตั้งใจ) และต้องเติมก่อนใช้จริง

1. **PII**: ของจริงมีชื่อ/เบอร์ลูกค้า (delivery) → ต้องมี hashing/tokenization ตั้งแต่ bronze และ policy tags ใน BigQuery
2. **Exactly-once end-to-end**: ตอนนี้ at-least-once + dedupe ใน dbt — ถ้าใช้ Iceberg จะทำ idempotent write ได้ที่ชั้น lake
3. **Backfill ที่ปลอดภัย**: `airflow dags backfill` ใช้ได้ แต่ควรมี `--full-refresh` policy เป็นลายลักษณ์อักษร
4. **Schema evolution**: `on_schema_change='append_new_columns'` ใน dbt + `union_by_name` ใน DuckDB — BigQuery external table ต้อง recreate เอง
5. **Access control**: แฟรนไชส์ซีควรเห็นแค่สาขาตัวเอง → authorized views / row-level security
6. **Disaster recovery**: Kafka retention 7 วัน + bronze เป็น source of truth → replay ได้ แต่ควรมี runbook
