# ADR-002: BigQuery เป็น warehouse หลัก; Databricks Free Edition เป็น module เรียนรู้เสริม

- **วันที่**: 2026-11-01
- **สถานะ**: Accepted

## บริบท
งบ < $50/เดือน ต้องการใช้ GCP และสนใจ Databricks ด้วย โปรเจคต้องการ "นำไปใช้งานจริงได้"

## ทางเลือกที่พิจารณา
1. **GCP + BigQuery** — free tier ครอบคลุมขนาดข้อมูลนี้แม้ใช้จริง, serverless, Looker Studio ฟรี
2. **Databricks Free Edition แทน BigQuery** — $0, ได้ Delta/Unity Catalog, แต่ serverless-only: streaming ได้แค่ `availableNow`
   (micro-batch), ไม่มี SLA, เงื่อนไขใช้เพื่อเรียนรู้ → ใช้กับร้านจริงไม่ได้; Databricks แบบจ่ายเงินแพงเกินงบมากที่ 5 สาขา
3. **ทั้งคู่เท่ากัน** — ซ้ำซ้อน, แบ่งเวลาเรียน, ไม่มีใครเป็น source of truth

## การตัดสินใจ
เลือก **1** เป็นแกน และทำ **2** เป็น milestone สุดท้าย (optional) โดยใช้ bronze เดียวกัน เพื่อเทียบ engine ด้วยข้อมูลเดียวกัน

## ผลที่ตามมา
- ง่ายขึ้น: ทาง production ชัด (Pub/Sub → BigQuery), ค่าใช้จ่ายคาดการณ์ได้
- ยากขึ้น: ต้องดูแล cross-DB macro เพิ่มถ้าทำ dbt-databricks ใน M10
- ทบทวนเมื่อ: องค์กรมี Databricks อยู่แล้ว หรือต้องการ ML platform ร่วมกับ data platform
