# 06 — (Optional) Databricks Free Edition: Lakehouse เปรียบเทียบ

## ทำไมเป็น "เสริม" ไม่ใช่ "แกน"

- Free Edition ใช้ได้เฉพาะ **serverless compute** และ streaming ไม่รองรับ trigger แบบ processing-time
  (ต้องใช้ `trigger(availableNow=True)` = micro-batch ที่สั่งรันเป็นรอบ) — ซึ่งที่จริงก็เพียงพอกับโจทย์ร้านอาหาร
- Free Edition มีไว้เรียน ไม่มี SLA ใช้งานจริงกับร้านไม่ได้ ส่วน Databricks แบบจ่ายเงินแพงเกินงบมากสำหรับ 5 สาขา
- แต่ Delta Lake + Unity Catalog เป็นทักษะที่ตลาดต้องการ และการมี "ประสบการณ์เทียบ BigQuery vs Databricks ด้วยข้อมูลเดียวกัน"
  เป็นคำตอบสัมภาษณ์ที่ดีมาก

## แผน 3–4 วัน

### วัน 1 — ขึ้น bronze เป็น Delta
1. สมัคร Databricks Free Edition → สร้าง workspace
2. อัปโหลด Parquet จาก `data/lake/bronze/orders` (หรือเชื่อม GCS ผ่าน external location ถ้าตั้งค่าได้) ไป Volume ใน Unity Catalog
3. Notebook: อ่าน Parquet → เขียน Delta `kinda.bronze.orders` partition by `dt`
   ```python
   (spark.read.parquet("/Volumes/kinda/raw/orders/")
        .write.format("delta").mode("overwrite").partitionBy("dt").saveAsTable("kinda.bronze.orders"))
   ```
4. ลอง `DESCRIBE HISTORY`, `RESTORE TABLE … VERSION AS OF` — time travel ที่ Parquet เปล่าทำไม่ได้

### วัน 2 — Streaming แบบ availableNow + Auto Loader
1. ใช้ **Auto Loader** (`cloudFiles`) อ่านไฟล์ใหม่ใน Volume แบบ incremental → Delta
   ```python
   (spark.readStream.format("cloudFiles").option("cloudFiles.format","parquet")
        .schema(ORDER_SCHEMA).load("/Volumes/kinda/raw/orders/")
        .writeStream.option("checkpointLocation", ckpt).trigger(availableNow=True)
        .toTable("kinda.bronze.orders_stream"))
   ```
2. ตั้ง Databricks **Job** รันทุก 5 นาที → นี่คือ "micro-batch streaming" ที่ Free Edition ทำได้
3. เทียบกับ Spark `stream_bronze.py` ของเรา: checkpoint เหมือนกัน, แต่ Auto Loader จัดการ file discovery/schema inference ให้

### วัน 3 — dbt บน Databricks
1. `poetry add --group databricks dbt-databricks` (สร้าง group ใหม่แบบ optional) → เพิ่ม target `dev_dbx` ใน `profiles.yml` (SQL warehouse serverless ใน Free Edition)
2. source `bronze` → ชี้ `kinda.bronze.*`; เพิ่ม `databricks__` dispatch ใน `cross_db.sql` ตรงที่ compile ไม่ผ่าน (คาดว่า `strftime`, `isodow`, `make_date`)
3. `dbt build --target dev_dbx` → เทียบผล `fct_branch_pnl_monthly` กับ DuckDB/BigQuery — ต้องเท่ากันทุกบาท (นี่คือ cross-engine regression test ที่ดีมาก)

### วัน 4 — Lakeflow Declarative Pipelines (เดิมคือ DLT) + สรุป
1. ลองสร้าง pipeline แบบ declarative สำหรับ bronze → silver (`stg_pos__orders` + dedupe + expectations)
2. เขียน ADR: **"BigQuery vs Databricks สำหรับ Kinda"** ครอบคลุม: ค่าใช้จ่ายที่ scale นี้, ops burden, ทักษะทีม, lock-in, streaming semantics

## คำถามที่ควรตอบได้หลังจบ
- Delta/Iceberg ให้อะไรที่ Parquet+hive partition ไม่ให้? (ACID, time travel, schema enforcement, compaction, deletes)
- Serverless micro-batch ทุก 5 นาที vs Spark continuous trigger 60 วิ — ต่างกันตรงไหนในทางปฏิบัติสำหรับร้านอาหาร? (เกือบไม่ต่าง)
- Unity Catalog กับ BigQuery IAM/policy tags — ใครคุม row-level ให้แฟรนไชส์เห็นแค่สาขาตัวเองได้ง่ายกว่า?
