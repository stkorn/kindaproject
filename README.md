# Kinda Data Platform

Data platform ด้านการเงินสำหรับร้านขนมปังไส้ครีมแฟรนไชส์ **Kinda** (5 สาขา: เชียงใหม่ 2, กรุงเทพ 2, ชุมพร 1)
สร้างขึ้นเพื่อ **ฝึกการทำงานจริงของ Data Engineer ครบทุกขั้นตอน** — จาก event ที่ POS ยิงออกมา จนถึง P&L รายสาขา,
ค่า royalty แฟรนไชส์ และการกระทบยอดเงินจาก Grab / LINE MAN / ShopeeFood — ด้วย stack ที่ใช้ในอุตสาหกรรม
และอยู่ในงบ cloud < $50/เดือน

```
POS (5 สาขา) ─► Kafka ─► Spark Structured Streaming ─► Data lake (Parquet, GCS) ─► BigQuery ◄─ dbt ◄─ Airflow 3
                            └─► hot metrics (5-min window) ─► dashboard                 └─► Looker Studio
```

| | |
|---|---|
| **Ingestion** | Kafka 3.8 (KRaft) · POS simulator ยิง JSON events real-time |
| **Streaming** | Spark 3.5 Structured Streaming — cold path (bronze) + hot path (windowed aggregates) |
| **Lake** | Parquet, hive-partitioned `bronze/<table>/dt=…` — local `./data/lake` หรือ `gs://` |
| **Warehouse** | DuckDB (dev บนเครื่อง) / BigQuery (cloud) — **SQL ชุดเดียว** สลับด้วย dbt target |
| **Transform** | dbt Core 1.10+ — 22 models, 49 tests, SCD2, incremental merge, cross-DB macros |
| **Orchestration** | Airflow 3.3 — daily close, weekly settlement recon, monthly royalty, streaming health |
| **Infra** | Docker Compose (Mac 24 GB) → Spot VM บน GCP ≈ $10–25/เดือน |

## เริ่มใน 5 นาที (ไม่ต้องมี Docker/cloud)

ต้องมี Python 3.11–3.14 และ [Poetry](https://python-poetry.org/docs/#installation) 2.x (`pipx install poetry`)

```bash
make install                   # poetry sync → .venv/ ตาม poetry.lock (ทุกเครื่องได้เวอร์ชันเดียวกัน)
make seeds backfill            # จำลองข้อมูล 12 เดือน: 487k บิล, 734k รายการ, 1.3M status events (~30 วินาที)
make dbt-deps dbt-build        # staging → marts บน DuckDB พร้อม test ทั้งหมด
make query                     # SQL shell (duckdb ตัวเดียวกับ dbt — ไม่ต้องติดตั้ง CLI)
```
```sql
select branch_id, year_month, revenue_ex_vat_thb, food_cost_pct, operating_margin_pct
from main_marts.fct_branch_pnl_monthly order by 1, 2;

select recon_status, count(*), sum(variance_thb) from main_marts.fct_delivery_reconciliation group by 1;
```

## เปิด stack เต็ม (Kafka + Spark + Airflow)

```bash
cp .env.example .env
make up-sim                    # ทุก service + POS simulator (เร่งเวลา 60 เท่า)
make stream-bronze             # Spark: Kafka → bronze parquet ทุก 60 วิ  (terminal แยก)
make stream-hot                # Spark: ยอดขายทุก 5 นาที ต่อสาขา  (terminal แยก)
make ui                        # Kafka UI :8080 · Spark :8081/:4040 · Airflow :8082
```

## โครงสร้าง repo

```
pyproject.toml     ← Python env ทั้ง repo (Poetry groups: dbt, dev, bigquery*, kafka*)  + poetry.lock (commit เสมอ)
config/            ← single source of truth ของธุรกิจ: สาขา, เมนู+ราคา(SCD2), สัญญา franchise, ค่าธรรมเนียม platform, พารามิเตอร์จำลอง
generator/         ← kinda_sim: backfill (ประวัติ), producer (real-time → Kafka), derive (ต้นทุน/settlement จาก bronze จริง)
spark/jobs/        ← stream_bronze.py (cold), stream_hot_metrics.py (hot), compact_bronze.py (small files)
dbt/kinda_finance/ ← staging → intermediate → marts/finance + marts/ops, macros/cross_db.sql, tests/
airflow/dags/      ← kinda_daily_finance, kinda_weekly_settlements, kinda_monthly_royalty, kinda_streaming_health
scripts/gcp/       ← 01 setup project · 02 sync lake + external tables · 03 deploy Spot VM
docs/              ← 01 architecture · 02 data model & finance logic · 03 learning roadmap (10 milestones + exercises)
                      04 production swap notes · 05 GCP setup & cost · 06 Databricks optional
docker-compose.yml, Makefile, .github/workflows/ci.yml
```

## เอกสาร

| | อ่านเมื่อ |
|---|---|
| [01 Architecture](docs/01-architecture.md) | อยากเห็นภาพรวม hot/cold path และเหตุผลการออกแบบ |
| [02 Data model & finance logic](docs/02-data-model.md) | ก่อนแก้ dbt — นิยามรายได้/VAT/คอมมิชชั่น/royalty/recon ทั้งหมดอยู่ที่นี่ |
| [03 Learning roadmap](docs/03-learning-roadmap.md) | **เริ่มที่นี่** — 10 milestones พร้อม exercise และ Definition of Done |
| [04 Production swap notes](docs/04-production-swap-notes.md) | ถามว่า "ถ้าใช้จริงจะเปลี่ยนอะไร" — ตอบทีละชั้น |
| [05 GCP setup](docs/05-gcp-setup.md) | ก่อน deploy — ประมาณการค่าใช้จ่ายและ guard rails |
| [06 Databricks optional](docs/06-databricks-optional.md) | หลังจบ M9 ถ้าอยากเทียบ lakehouse |

## การตัดสินใจสำคัญ (สรุปจาก ADR)

1. **Real-time ไม่ใช่ความต้องการของการเงิน** — P&L/royalty/recon เป็น batch; hot path 1–5 นาทีมีไว้สำหรับ ops dashboard และ alert เท่านั้น
   Kafka/Spark ถูก size สำหรับ 50–500 สาขาและเพื่อการเรียนรู้ ของจริงที่ 5 สาขาจะใช้ Pub/Sub → BigQuery subscription
2. **BigQuery เป็นแกน, Databricks Free เป็น module เสริม** — Free Edition ไม่ใช่ production และ streaming ได้แค่ micro-batch;
   BigQuery อยู่ใน free tier แม้ใช้จริง
3. **DuckDB สำหรับ dev** — dbt build ทั้งโปรเจคใน 15 วินาทีบนเครื่อง ไม่มีค่าใช้จ่าย ไม่ต้องมี network; SQL เดียวกันรันบน BigQuery ผ่าน `adapter.dispatch`
4. **bronze คือ source of truth ไม่ใช่ Kafka** — Kafka retention 7 วัน; ทุกอย่าง replay จาก Parquet ได้
5. **ตัวเลข hot ≠ cold และนั่นถูกต้อง** — hot นับตอน created, cold นับตอน completed หลังหัก void/cancel/VAT

## License
MIT — ใช้เรียน ใช้สอน ดัดแปลงได้อิสระ
