"""Batch job: รวมไฟล์ Parquet เล็กๆ ของ bronze partition เป็นไฟล์ใหญ่ (small-files compaction)

ปัญหา: streaming เขียนไฟล์ทุก 60 วิ → 1 วันมี ~800 ไฟล์เล็กต่อตาราง → BigQuery external table / DuckDB ช้ามาก
วิธี: หลังปิดวัน Airflow เรียก job นี้ให้อ่าน partition ทั้งวันแล้วเขียนทับเป็น 1-2 ไฟล์

รัน:  spark-submit compact_bronze.py --date 2026-11-01 --tables orders,order_items,order_status_events
ข้อควรระวัง: เขียนลง path ชั่วคราวก่อน แล้วค่อยสลับ เพื่อไม่ให้ reader เห็น partition ว่างระหว่างทาง
"""
from __future__ import annotations

import argparse

from common import LAKE_ROOT, build_spark


def compact(spark, table: str, dt: str, target_files: int) -> None:
    src = f"{LAKE_ROOT}/bronze/{table}/dt={dt}"
    tmp = f"{LAKE_ROOT}/_compact_tmp/{table}/dt={dt}"
    df = spark.read.parquet(src)
    n_before = df.rdd.getNumPartitions()
    rows = df.count()
    if rows == 0:
        print(f"[{table}] {dt}: empty, skip")
        return
    # dedupe ตาม event_id ถ้ามี (Kafka at-least-once อาจซ้ำ) — bronze ยังเก็บ raw แต่ไม่จำเป็นต้องเก็บซ้ำ
    if "event_id" in df.columns:
        df = df.dropDuplicates(["event_id"])
    df.coalesce(target_files).write.mode("overwrite").parquet(tmp)

    # สลับ: อ่านจาก tmp เขียนทับ src (ใน object storage จริงควรใช้ rename/atomic swap ของ FS)
    spark.read.parquet(tmp).write.mode("overwrite").parquet(src)
    hadoop = spark._jvm.org.apache.hadoop.fs.Path
    fs = hadoop(tmp).getFileSystem(spark._jsc.hadoopConfiguration())
    fs.delete(hadoop(tmp), True)
    print(f"[{table}] {dt}: {rows:,} rows, {n_before} → {target_files} files")


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--date", required=True)
    ap.add_argument("--tables", default="orders,order_items,order_status_events")
    ap.add_argument("--target-files", type=int, default=1)
    a = ap.parse_args()
    spark = build_spark("kinda-compact-bronze")
    for t in a.tables.split(","):
        compact(spark, t.strip(), a.date, a.target_files)


if __name__ == "__main__":
    main()
