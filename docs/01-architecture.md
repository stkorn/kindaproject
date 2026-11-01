# 01 — Architecture

## 1. โจทย์ธุรกิจ → ความต้องการข้อมูล

| ผู้ใช้ | คำถามที่ต้องตอบ | ความสดที่ต้องการ | ที่มาใน platform |
|---|---|---|---|
| HQ ops | วันนี้แต่ละสาขาขายได้เท่าไร สาขาไหนเงียบผิดปกติ | 1–5 นาที | **Hot path**: Spark Streaming → `kinda_hot.sales_5min` |
| ผู้จัดการสาขา | ชั่วโมงไหนขายดี ควรอบขนมปังเท่าไร | รายวัน | `rpt_hourly_sales_profile`, `rpt_product_mix_daily` |
| ฝ่ายบัญชี | P&L รายสาขา, VAT, ต้นทุนจริง vs ทฤษฎี | รายวัน/รายเดือน | `fct_branch_pnl_monthly`, `fct_sales_daily` |
| ฝ่ายบัญชี | Grab/LINE MAN/Shopee โอนเงินครบไหม | รายสัปดาห์ | `fct_delivery_reconciliation`, `rpt_delivery_recon_summary` |
| ฝ่าย franchise | แฟรนไชส์แต่ละรายต้องจ่าย royalty เท่าไร | รายเดือน | `fct_franchise_royalty_monthly` |
| ผู้บริหาร | HQ ทำกำไรจากอะไรบ้าง | รายเดือน | `fct_hq_pnl_monthly` |

> ข้อสรุปสำคัญจากการวิเคราะห์ (ดูบทสนทนาการออกแบบ): **งานการเงินทั้งหมดเป็น batch** มีแค่ operational dashboard/alert
> ที่ควร "ใกล้ real-time" และ micro-batch 1–5 นาทีเพียงพอ Kafka/Spark จึงถูก size ไว้สำหรับการเติบโตถึง 50–500 สาขา
> และเพื่อการเรียนรู้ ไม่ใช่ความจำเป็นของร้าน 5 สาขาในวันนี้

## 2. ภาพรวม

```
                 ┌─────────────────────────────── SOURCES ───────────────────────────────┐
                 │  POS 5 สาขา (จำลอง: kinda_sim.producer)     Delivery platform files   │
                 │  ERP-lite ต้นทุน (kinda_sim.derive costs)   (kinda_sim.derive settl.)  │
                 └───────────────┬───────────────────────────────────────┬───────────────┘
                                 │ JSON events (key = order_id)          │ CSV/Parquet รายรอบ
                                 ▼                                       │
        ┌──────────────── Kafka (KRaft) ────────────────┐                │
        │ pos.orders.v1   pos.order_status.v1   .dlq    │                │
        └───────┬───────────────────────────┬───────────┘                │
                │                           │                            │
     ┌──────────▼──────────┐     ┌──────────▼──────────────┐             │
     │ Spark Structured    │     │ Spark Structured        │             │
     │ Streaming (HOT)     │     │ Streaming (COLD)        │             │
     │ window 5 min        │     │ trigger 60 s            │             │
     │ watermark 10 min    │     │ foreachBatch → Parquet  │             │
     └──────────┬──────────┘     └──────────┬──────────────┘             │
                │                           ▼                            ▼
                │              ┌─────────────────────────────────────────────────┐
                │              │  DATA LAKE  (local ./data/lake  |  gs://bucket) │
                │              │  bronze/<table>/dt=YYYY-MM-DD/*.parquet         │
                │              │  orders, order_items, order_status_events,      │
                │              │  branch_daily_costs, platform_settlements(+lines)│
                │              │  hq_supply_invoices                             │
                │              └──────────────────────┬──────────────────────────┘
                │                                     │ external tables / read_parquet
                ▼                                     ▼
     ┌─────────────────────┐          ┌────────────────────────────────────────┐
     │ BigQuery kinda_hot  │          │  WAREHOUSE  (DuckDB dev | BigQuery)    │
     │ (console ใน local)  │          │  staging (views) → intermediate →      │
     └──────────┬──────────┘          │  marts: fct_orders (incremental),      │
                │                     │  fct_sales_daily, fct_branch_pnl_monthly│
                │                     │  fct_franchise_royalty_monthly,        │
                │                     │  fct_delivery_reconciliation, ...      │
                │                     └───────────────┬────────────────────────┘
                │                                     │        ▲
                │                                     │        │ dbt build (seed/run/test)
                │                                     │   ┌────┴─────────────────────────┐
                │                                     │   │ Airflow 3                     │
                │                                     │   │ kinda_daily_finance   01:30   │
                │                                     │   │ kinda_weekly_settlements จ. 03:00│
                │                                     │   │ kinda_monthly_royalty 1st 06:00│
                │                                     │   │ kinda_streaming_health */15   │
                │                                     │   └──────────────────────────────┘
                ▼                                     ▼
          ┌─────────────────────────────────────────────────────┐
          │  Looker Studio (ฟรี) / Metabase  — dashboards      │
          │  exports/royalty/<YYYY-MM>/*.csv — ส่งฝ่ายบัญชี    │
          └─────────────────────────────────────────────────────┘
```

## 3. Hot path vs Cold path — ทำไมต้องมีสองทาง

| | Hot (Spark window agg) | Cold (bronze → dbt) |
|---|---|---|
| คำถาม | "ตอนนี้ขายได้เท่าไร" | "เดือนนี้กำไรเท่าไร" |
| latency | 1–5 นาที | รายวัน (T+1 01:30) |
| ความถูกต้อง | ≈ (นับบิลตอน created ไม่รอ completed, บิล void ยังรวม) | ตัวเลขทางการ (final status, SCD2 ราคา, VAT, คอมมิชชั่น) |
| state | ใน Spark checkpoint, หายได้ สร้างใหม่ได้ | ใน warehouse, มี test, มี lineage |
| ใครดู | ops dashboard | บัญชี/ผู้บริหาร |

บทเรียน: **ตัวเลขสองทางจะไม่ตรงกัน และนั่นถูกต้อง** หน้าที่ของ data engineer คืออธิบายให้ business เข้าใจว่าต่างกันทำไม (void/cancel, late events, VAT) ไม่ใช่พยายามบังคับให้เท่ากัน

## 4. Layering ใน warehouse (Medallion แบบ dbt)

| Layer | ที่อยู่ | materialization | หลักการ |
|---|---|---|---|
| **bronze** | data lake (Parquet) | ไฟล์ | raw, append-only, มีซ้ำได้, เก็บ `_raw` และ Kafka offset |
| **staging** `stg_*` | schema `staging` | view | 1:1 กับ source, rename/cast/dedupe เท่านั้น ไม่ join |
| **intermediate** `int_*` | schema `intermediate` | view | logic กลาง reuse ได้ (final status, costed items) |
| **marts** `dim_*`/`fct_*`/`rpt_*` | schema `marts` | table / incremental | ตัวเลขที่ business ใช้ ตั้งชื่อตาม Kimball |

## 5. Environments

| | Local (dev) | Cloud (prod-like) |
|---|---|---|
| Data lake | `./data/lake` | `gs://kinda-lake-<project>` |
| Warehouse | DuckDB `./data/kinda.duckdb` | BigQuery `asia-southeast1` |
| Kafka/Spark/Airflow | docker compose บน Mac | docker compose บน Spot VM 1 ตัว |
| dbt target | `dev_duckdb` | `dev_bq` (คน) / `prod_bq` (Airflow) |
| ค่าใช้จ่าย | $0 | ≈ $10–25/เดือน (VM spot เปิดเฉพาะเวลาใช้ + BigQuery free tier) |

โค้ดชุดเดียวกันทั้งสองที่ สลับด้วย env var (`KINDA_LAKE_ROOT`, `DBT_TARGET`) เท่านั้น — นี่คือเป้าหมายหลักของ "dev/prod parity"

## 6. Data contracts

- **Kafka message** = JSON ตาม `spark/jobs/common.py::ORDER_SCHEMA` (มี `schema_version`) — ถ้า POS จะเปลี่ยน field ต้อง bump เป็น `pos.orders.v2` ไม่แก้ v1
- **bronze → dbt** = `models/staging/_sources.yml` (มี freshness SLA 36/72 ชม.)
- **marts → BI** = `_finance.yml` (คอลัมน์ + test) — เปลี่ยนชื่อคอลัมน์ใน mart ถือเป็น breaking change

## 7. สิ่งที่ตั้งใจ "ยังไม่ทำ" (และควรทำเมื่อ scale)

ดู `04-production-swap-notes.md` — สรุปสั้นๆ: Schema Registry (Avro), Delta/Iceberg แทน Parquet เปล่า, Dataflow/Pub/Sub แทน self-hosted Kafka/Spark, Cloud Composer แทน Airflow บน VM, Secret Manager, Terraform, data catalog
