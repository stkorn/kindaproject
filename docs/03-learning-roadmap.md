# 03 — Learning Roadmap (10 milestones ≈ 8–10 สัปดาห์ ที่ 6–8 ชม./สัปดาห์)

หลักการของ roadmap นี้ในฐานะ coach:

1. **ทุก milestone จบด้วย "ของที่ใช้ได้"** ไม่ใช่แค่อ่านจบ — มี Definition of Done ชัดเจน
2. **Exercise ⭐ = ทำเอง ห้ามดู solution ก่อน** โค้ดใน repo คือ reference ที่คุณจะเทียบ "หลัง" ทำเสร็จ
3. **ทำพัง แล้วซ่อม** — หลาย exercise ตั้งใจให้คุณทำให้ระบบพังก่อน (kill Spark, ส่ง event ซ้ำ) เพราะงานจริงคือการแก้ของพัง
4. **เขียน ADR** (Architecture Decision Record) สั้นๆ ทุกครั้งที่ตัดสินใจอะไร ใน `docs/adr/NNN-*.md` — นี่คือสิ่งที่ทำให้ portfolio ต่างจากคนอื่น

> ลำดับถูกออกแบบให้ "เห็นภาพรวมก่อน แล้วค่อยลงลึกทีละชั้น": เริ่มจาก batch end-to-end (ง่าย เห็นผลเร็ว)
> แล้วค่อยใส่ streaming ซึ่งยากกว่า ไม่ใช่เริ่มจาก Kafka วันแรก

---

## M0 — Setup & ภาพรวม (½ วัน)

**ทำ**
```bash
git clone … && cd kinda-data-platform
make install                 # Poetry: สร้าง .venv จาก poetry.lock  (ไม่ต้อง activate — Makefile ใช้ `poetry run`)
make seeds backfill          # ข้อมูล 12 เดือน ~30 วินาที
make dbt-deps dbt-build      # 22 models + 49 tests บน DuckDB
make query                   # select * from main_marts.fct_branch_pnl_monthly limit 5;
```
**อ่าน** `docs/01-architecture.md`, `docs/02-data-model.md`, `pyproject.toml`

**DoD** ✅ `dbt build` ผ่าน 100% บนเครื่องคุณ ✅ ตอบได้ว่าสาขาไหนกำไรดีสุดและทำไม (hint: royalty)

**⭐ Exercises**
1. เขียน query หา "วันที่ยอดขายรวมสูงสุด" และอธิบายด้วย `config/simulation.yaml` ว่าทำไม
2. **Poetry**: `poetry show --tree dbt-duckdb` → duckdb เวอร์ชันไหนถูก lock และใครดึงมา? ลอง `poetry add --group dev ipython`
   ดูว่า `poetry.lock` เปลี่ยนตรงไหน แล้วตอบ: ทำไมต้อง commit `poetry.lock` แต่ไม่ commit `.venv/`

---

## M1 — Data generation & realism (1 สัปดาห์)

เป้าหมาย: เข้าใจข้อมูลที่จะไหลผ่าน platform ทุกฟิลด์ ก่อนจะสร้าง pipeline

**อ่าน** `generator/kinda_sim/{catalog,patterns,orders}.py`

**⭐ Exercises**
1. เพิ่มสินค้าใหม่ "ครัวซองต์ไส้ครีม" ราคา 55 ต้นทุน 19 ใน `menu.yaml` → รัน `make seeds backfill dbt-build` → test ไหน fail? ทำไม? (hint: `seed_product_prices`)
2. เพิ่มสาขาที่ 6 "Kinda ภูเก็ต" (region South, delivery_share 0.35, เปิด 2026-06-01) ให้ pipeline ทั้งเส้นรองรับโดยแก้ **config เท่านั้น** — ถ้าต้องแก้โค้ด แปลว่า design มีจุดอ่อน จดไว้
3. จำลอง "POS ส่ง event ซ้ำ": แก้ `backfill.py` ให้เขียน orders ของวันหนึ่งสองรอบ แล้วดูว่า `stg_pos__orders` จัดการได้ไหม (ควรได้ — เพราะอะไร?)
4. เขียน unit test ใน `generator/tests/` ว่า `expected_orders` ของ CNX ช่วงสงกรานต์สูงกว่าปกติ และ BKK ต่ำกว่า

**DoD** ✅ เพิ่มสาขา/สินค้าได้โดยไม่แก้โค้ด ✅ `make test-gen` ผ่าน

---

## M2 — dbt: staging → marts & testing (1.5 สัปดาห์)

เป้าหมาย: เป็นเจ้าของ warehouse layer ทั้งหมด อธิบายทุก model ได้

**อ่าน** `dbt/kinda_finance/models/**`, `macros/cross_db.sql`, `dbt docs` (`make dbt-docs`)

**⭐ Exercises**
1. **Lineage**: เปิด dbt docs → ไล่จาก `fct_hq_pnl_monthly` ย้อนกลับถึง bronze วาดเป็นภาพด้วยมือ
2. **เขียน mart ใหม่** `rpt_promo_effectiveness`: ต่อ promo_code — จำนวนบิล, ส่วนลดที่ร้านออก, avg bill เทียบบิลไม่มีโปร, contribution margin ต่อบิล → โปร RAINY10 คุ้มไหม?
3. **Test ใหม่**: singular test ว่า Σ `fct_sales_daily.revenue_ex_vat_thb` รายเดือน = `fct_branch_pnl_monthly.revenue_ex_vat_thb` ทุกสาขา
4. **SCD2**: เปลี่ยนราคานมเย็นเป็น 49 ตั้งแต่ 2026-09-01 ใน `menu.yaml` → generate ใหม่ → `int_order_items_costed.price_check` ต้องยังเป็น `ok` ทั้งหมด — ถ้าไม่ ตามหาว่าทำไม
5. **Incremental**: รัน `make backfill-small` แล้ว `dbt build` สองรอบ — รอบสองช้าหรือเร็วกว่า? ดู compiled SQL ใน `target/run/` ว่า `is_incremental()` ทำอะไร แล้วลองลบ 3 วันล่าสุดออกจาก lake → `dbt run -s fct_orders` ยังถูกไหม?
6. **Cross-DB**: เขียน macro `week_start(date)` ที่ทำงานทั้ง DuckDB และ BigQuery ใน `cross_db.sql` แล้วใช้ใน `fct_sales_daily`

**DoD** ✅ มี mart ของตัวเองพร้อม test + description ✅ อธิบาย incremental lookback ได้ภายใน 2 นาที

---

## M3 — Docker stack & Kafka (1 สัปดาห์)

เป้าหมาย: Kafka ทำงานบนเครื่อง เห็น event วิ่ง เข้าใจ partition/key/offset ด้วยมือ

```bash
cp .env.example .env
make up                       # Kafka, Kafka UI, Spark, Airflow
make ui                       # URL ทั้งหมด
make producer-dry             # ดู event ก่อน
make producer                 # ยิงเข้า Kafka จริง (เร่ง 60 เท่า)
make kafka-tail               # อ่านกลับ
```
เปิด Kafka UI (localhost:8080) → topic `pos.orders.v1` → ดู message กระจายใน 5 partitions

**⭐ Exercises**
1. ส่ง 1,000 event แล้วดูว่า `order_id` เดียวกันอยู่ partition เดียวเสมอไหม (ทำไมสำคัญ? → ลำดับ status events)
2. เปลี่ยน key เป็น `branch_id` → เกิดอะไรกับ distribution? (hot partition) → เขียน ADR ว่าทำไมใช้ `order_id`
3. เขียน consumer เล็กๆ ด้วย `confluent_kafka` ที่นับยอดขายต่อสาขาแบบ running total (ไม่ใช้ Spark) — นี่คือ "streaming" ในรูปแบบดิบที่สุด
4. `docker compose stop kafka` ระหว่าง producer รัน → producer ทำอะไร? (acks=all, retries) → start กลับมา → message หายไหม?
5. ตั้ง `retention.ms` ของ topic เป็น 60000 (1 นาที) → ดู message หาย → เรียนรู้ว่าทำไม bronze ต้องเป็น source of truth ไม่ใช่ Kafka

**DoD** ✅ อธิบาย partition/key/offset/consumer group/retention ได้ด้วยตัวอย่างจากโปรเจค

---

## M4 — Spark Structured Streaming: Cold path (1.5 สัปดาห์)

เป้าหมาย: Kafka → bronze Parquet ทำงานต่อเนื่อง และคุณรู้วิธี debug เมื่อมันพัง

```bash
make stream-bronze            # ค้างไว้
# terminal อื่น
make producer
ls data/lake/bronze/orders/dt=$(date +%F)/      # ไฟล์ใหม่ทุก 60 วิ
```
เปิด Spark UI localhost:4040 → tab Structured Streaming → ดู input rate / batch duration

**อ่าน** `spark/jobs/stream_bronze.py` ทีละบรรทัด

**⭐ Exercises**
1. **Checkpoint**: kill job (Ctrl-C) ระหว่าง producer รัน → start ใหม่ → ตรวจว่าไม่มี event หาย/ซ้ำ (เทียบจำนวนใน Kafka UI กับ `count(*)` จาก parquet) → ถ้าซ้ำ ซ้ำเพราะอะไร (foreachBatch ไม่ idempotent!) → แก้: เขียนด้วย `batch_id` ใน path หรือ dedupe ที่ compaction
2. **Schema evolution**: ส่ง message ที่มี field ใหม่ `tip_thb` → เกิดอะไร? → ส่ง message ที่ไม่มี `branch_id` → ควรไป DLQ (`pos.orders.dlq`) — implement DLQ routing
3. **Small files**: รัน 1 ชั่วโมง นับไฟล์ใน partition → รัน `compact_bronze.py` → เทียบเวลา `dbt run -s stg_pos__orders` ก่อน/หลัง
4. **Trigger tuning**: เปลี่ยน `BRONZE_TRIGGER` เป็น 5s / 5 min → trade-off อะไร? เขียน ADR
5. **Backpressure**: ตั้ง `--speed 3600` (1 วินาที = 1 ชั่วโมงร้าน) → Spark ตามทันไหม? `maxOffsetsPerTrigger` ช่วยอะไร?

**DoD** ✅ job รัน 2 ชม. ไม่ล้ม ✅ kill-restart แล้วข้อมูลครบ ✅ มี DLQ

---

## M5 — Spark Streaming: Hot path & windows (1 สัปดาห์)

```bash
make stream-hot               # console sink
```
**อ่าน** `spark/jobs/stream_hot_metrics.py`

**⭐ Exercises**
1. ตั้ง producer `--late-rate 0.3` → ดูว่า event ที่ช้ากว่า watermark 10 นาทีถูกทิ้ง → ลด watermark เหลือ 1 นาที → ยอดในหน้าต่างเปลี่ยนไหม? อธิบายให้ "ผู้จัดการร้าน" ฟังว่า watermark คืออะไร
2. เพิ่ม aggregation ใหม่: **top-3 สินค้าขายดีใน 15 นาทีล่าสุด ต่อสาขา** (ต้อง explode items, sliding window)
3. **Silent branch alert** ใน Spark: ใช้ `flatMapGroupsWithState` หรือวิธีง่ายกว่า — branch ที่ไม่มีบิล 30 นาทีช่วงเปิดร้าน → print alert
4. เปลี่ยน sink เป็น `parquet` → ทำไมได้แค่ append (window ที่ปิดแล้ว)? → นี่คือข้อจำกัดจริงที่ต้องเลือก sink ให้เหมาะ
5. เทียบยอด hot (console) กับ cold (`fct_sales_daily`) ของวันเดียวกัน → ต่างกันกี่ % → เขียนอธิบาย 3 สาเหตุ

**DoD** ✅ อธิบาย event time / processing time / watermark / output mode ได้พร้อมตัวอย่างจริง

---

## M6 — Airflow 3: orchestration รายวัน (1 สัปดาห์)

เปิด Airflow UI (localhost:8082) → เปิด DAG `kinda_daily_finance` → trigger ด้วย `make airflow-trigger-daily`

**อ่าน** `airflow/dags/*.py` — สังเกต: sensor รอ "ข้อมูล" ไม่ใช่รอ "เวลา", ทุก task idempotent, env แยก config ออกจากโค้ด

**⭐ Exercises**
1. **Backfill**: `airflow dags backfill kinda_daily_finance -s 2026-10-25 -e 2026-10-31` → ดูว่า dbt incremental ทำงานถูกไหมเมื่อรันย้อนหลัง "ไม่เรียงวัน"
2. **Failure handling**: ทำให้ `derive_daily_costs` fail (ลบ partition) → ดู retry → เพิ่ม `on_failure_callback` ส่ง Slack/LINE Notify
3. **Data-aware scheduling**: เปลี่ยนให้ `kinda_monthly_royalty` ใช้ **Asset** (Airflow 3) ของ `fct_orders` แทน `ExternalTaskSensor` → อะไรดีกว่า?
4. **dbt ใน Airflow แบบ production**: แทน `BashOperator("dbt build")` ด้วย **Astronomer Cosmos** ให้แต่ละ model เป็น task → เห็น lineage ใน Airflow → trade-off?
5. **SLA**: ถ้า `dbt_build` ไม่เสร็จก่อน 06:00 ต้องแจ้ง → implement ด้วย Airflow 3 deadline alerts หรือ sensor+timeout

**DoD** ✅ daily DAG รันเองทุกคืนบนเครื่องคุณ 3 คืนติด ✅ backfill 1 สัปดาห์ผ่าน

---

## M7 — Reconciliation & finance ops (1 สัปดาห์)

เป้าหมาย: เข้าใจงานบัญชีจริง — นี่คือสิ่งที่ทำให้ data engineer "คุยกับ finance รู้เรื่อง"

**อ่าน** `fct_delivery_reconciliation.sql`, `fct_franchise_royalty_monthly.sql`, `kinda_weekly_settlements.py`

**⭐ Exercises**
1. รัน weekly DAG → เปิด `rpt_delivery_recon_summary` → ทำ "exception report" เป็น CSV ที่ทีมบัญชีเอาไปทวง Grab ได้เลย (ต้องมี platform_order_ref, วันที่, ยอดคาด, ยอดจ่าย, ส่วนต่าง)
2. Grab เปลี่ยน GP เป็น 32% ตั้งแต่ 2026-09-01 → ทำ `seed_delivery_platforms` เป็น SCD2 (เหมือนราคา) → recon ต้องถูกทั้งก่อน/หลัง
3. แฟรนไชส์ BKK02 ขอ "ยกเว้น min royalty 3 เดือนแรก" → เพิ่มใน `franchise_terms.yaml` + logic โดยไม่ hardcode
4. **Variance analysis**: สาขาไหน `cogs_variance` สูงสุด (ของเสีย/รั่วไหล)? สร้าง `rpt_cogs_variance_monthly` + alert ถ้า variance > 8% ของ theoretical
5. เขียน "Finance data dictionary" 1 หน้า จาก `_finance.yml` ให้ฝ่ายบัญชีอ่าน (ภาษาคน ไม่ใช่ชื่อคอลัมน์)

**DoD** ✅ ทีมบัญชี (สมมติ) ใช้ report ได้โดยไม่ต้องถามคุณ

---

## M8 — Deploy GCP ภายในงบ (1 สัปดาห์)

```bash
# ใน .env: GCP_PROJECT=... 
make gcp-setup                # bucket, datasets, SA, budget alert
make gcp-sync                 # bronze → GCS + external tables
make gcp-dbt                  # dbt build --target dev_bq  ← SQL ชุดเดิม!
make vm-create                # Spot VM + docker compose
```
**อ่าน** `docs/05-gcp-setup.md`, `scripts/gcp/*.sh`

**⭐ Exercises**
1. เทียบ `dbt build` บน DuckDB vs BigQuery — model ไหน compile ต่างกัน? (`target/compiled`) macro ไหนทำงาน?
2. ดู BigQuery "bytes billed" ของ `fct_orders` full refresh vs incremental → partition pruning ทำงานไหม? (hint: `INFORMATION_SCHEMA.JOBS`)
3. ตั้ง Spark บน VM เขียนตรงไป `gs://` (`KINDA_LAKE_ROOT=gs://…`) → GCS connector ต้องการอะไร? → external table เห็นไฟล์ใหม่ทันทีไหม?
4. Looker Studio: ต่อ `fct_sales_daily` + `fct_branch_pnl_monthly` ทำ dashboard 1 หน้า (ยอดวันนี้ vs 7 วัน, P&L รายสาขา, recon status)
5. ปิด VM 16 ชม./วัน ด้วย Cloud Scheduler + Cloud Function (หรือ `gcloud compute instances add-resource-policies`) → ดูบิลสิ้นเดือน
6. **Cost post-mortem**: หลัง 2 สัปดาห์ เปิด Billing report → อะไรแพงสุด? ตรงกับที่คาดไหม?

**DoD** ✅ dashboard บน Looker Studio จากข้อมูลที่ไหลผ่าน Kafka→Spark→GCS→BigQuery→dbt จริง ✅ บิล < $25

---

## M9 — Production hardening & CI/CD (1 สัปดาห์)

**⭐ Exercises**
1. GitHub Actions (`.github/workflows/ci.yml`) รันผ่านบน repo ของคุณ → เพิ่ม job `dbt-bigquery-compile` ด้วย Workload Identity Federation (ไม่ใช้ key file)
2. **Slim CI**: ใน PR รัน `dbt build --select state:modified+ --defer --state prod-manifest` เท่านั้น
3. **Observability**: Spark metrics → Prometheus (JMX exporter) → Grafana หรือง่ายกว่า: Airflow DAG `kinda_streaming_health` ส่ง metric ไป Cloud Monitoring → alert policy
4. **Runbook**: เขียน `docs/runbook.md` — "ถ้า bronze หยุดเข้า 30 นาที ทำอะไร", "ถ้า dbt test fail ตอน 02:00 ใครรับ", "วิธี replay Kafka 3 วันย้อนหลัง"
5. **Terraform**: แปลง `scripts/gcp/01,02` เป็น Terraform (bucket, datasets, SA, external tables)
6. **Security review**: service account มีสิทธิ์เกินจำเป็นตรงไหน? ลดเหลือ least privilege

**DoD** ✅ PR ทุกอันผ่าน CI ก่อน merge ✅ มี runbook ✅ ไม่มี key file ใน VM

---

## M10 (optional) — Databricks Free Edition: Lakehouse เปรียบเทียบ (3–4 วัน)

ดู `docs/06-databricks-optional.md` — เอา bronze เดียวกันไปทำ Delta Lake + Unity Catalog + micro-batch ด้วย `availableNow`
เพื่อให้ตอบคำถามสัมภาษณ์ "BigQuery vs Databricks เลือกอย่างไร" ได้จากประสบการณ์จริง

---

## สิ่งที่ควรมีใน portfolio เมื่อจบ

- README ที่มี architecture diagram + "ทำไมเลือกแบบนี้" + "ถ้าใช้จริงจะเปลี่ยนอะไร" (คัดจาก docs/01, 04)
- ADR 8–12 ฉบับ (สั้น ½ หน้า) — recruiter/hiring manager ชอบมาก เพราะเห็น "วิธีคิด"
- Screenshot: Kafka UI, Spark streaming tab, Airflow DAG graph, dbt lineage, Looker Studio dashboard, GCP billing < $25
- Blog post 1 ชิ้น: "Real-time จำเป็นจริงไหมสำหรับร้านอาหาร 5 สาขา — บทเรียนจากการสร้าง platform ด้วย Kafka/Spark แล้วพบว่า micro-batch พอ"

## เมื่อติด

1. อ่าน error ให้จบ (จริงๆ) → หา keyword → doc ทางการก่อน Stack Overflow
2. ย่อปัญหาให้เล็กที่สุดที่ยัง reproduce ได้ (1 สาขา 1 วัน 10 บิล)
3. จดสิ่งที่ลองแล้วไม่เวิร์ก — บ่อยครั้งคำตอบอยู่ในรายการนั้น
4. ถาม (coach/community) พร้อม: สิ่งที่คาด, สิ่งที่เกิด, สิ่งที่ลองแล้ว, โค้ด/log ย่อ
