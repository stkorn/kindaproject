"""Spark Structured Streaming: Kafka → Bronze Parquet (raw, append-only, partition dt=)

เส้นทาง "cold path" ของ platform — เก็บทุก event ไว้ก่อนในรูปที่ใกล้ต้นฉบับที่สุด
แล้วปล่อยให้ dbt (batch รายวัน) ทำความสะอาด/คำนวณการเงินทีหลัง

สิ่งที่ฝึกจาก job นี้:
  1. อ่าน Kafka ด้วย startingOffsets=earliest ครั้งแรก, ครั้งต่อไป resume จาก checkpoint อัตโนมัติ
  2. parse JSON ด้วย schema ที่ประกาศไว้ + เก็บ raw string ไว้ด้วย (_raw) เผื่อ schema เปลี่ยน
  3. explode items ออกเป็นตารางแยก (order_items) ให้ตรง layout ที่ backfill สร้าง
  4. partition ตาม dt (วันขาย ไม่ใช่วันที่ประมวลผล) → dbt อ่านเฉพาะ partition ที่ต้องการ
  5. foreachBatch เพื่อเขียนหลายตารางจาก stream เดียว ภายใน micro-batch เดียวกัน
  6. trigger ทุก 60 วิ — ไม่ใช่ continuous — เพราะไฟล์ Parquet เล็กเกินไปจะทำให้ BigQuery/DuckDB ช้า

รัน (ใน container spark):
  spark-submit /opt/kinda/spark/jobs/stream_bronze.py
"""
from __future__ import annotations

import os

from common import (
    KAFKA_BOOTSTRAP,
    ORDER_SCHEMA,
    STATUS_SCHEMA,
    TOPIC_ORDERS,
    TOPIC_STATUS,
    bronze_path,
    build_spark,
    checkpoint_path,
)
from pyspark.sql import DataFrame
from pyspark.sql import functions as F

TRIGGER = os.environ.get("BRONZE_TRIGGER", "60 seconds")


def read_topic(spark, topic: str) -> DataFrame:
    return (
        spark.readStream.format("kafka")
        .option("kafka.bootstrap.servers", KAFKA_BOOTSTRAP)
        .option("subscribe", topic)
        .option("startingOffsets", "earliest")
        .option("failOnDataLoss", "false")      # ถ้า Kafka retention ลบ offset เก่าไปแล้ว ไม่ต้อง crash
        .option("maxOffsetsPerTrigger", 50000)  # จำกัดขนาด batch กัน OOM ตอน backlog ใหญ่
        .load()
    )


def with_ingest_meta(df: DataFrame) -> DataFrame:
    """metadata มาตรฐานของ bronze ทุกตาราง: มาจากไหน เมื่อไหร่ ตำแหน่ง Kafka เท่าไหร่"""
    return (
        df.withColumn("_kafka_topic", F.col("topic"))
          .withColumn("_kafka_partition", F.col("partition"))
          .withColumn("_kafka_offset", F.col("offset"))
          .withColumn("_kafka_ts", F.col("timestamp"))
          .withColumn("_ingested_at", F.current_timestamp())
    )


def write_orders_batch(batch: DataFrame, batch_id: int) -> None:
    """ถูกเรียกทุก micro-batch: แยก header / items แล้ว append ลง bronze"""
    if batch.isEmpty():
        return
    parsed = (
        with_ingest_meta(batch)
        .withColumn("_raw", F.col("value").cast("string"))
        .withColumn("j", F.from_json(F.col("_raw"), ORDER_SCHEMA))
    )
    header = (
        parsed.select("j.*", "_raw", "_kafka_topic", "_kafka_partition", "_kafka_offset", "_kafka_ts", "_ingested_at")
        .drop("items")
        .withColumn("dt", F.col("order_date"))
    )
    items = (
        parsed.select(F.col("j.order_date").alias("dt"), F.explode("j.items").alias("it"), "_ingested_at")
        .select("it.*", "dt", "_ingested_at")
    )
    header.write.mode("append").partitionBy("dt").parquet(bronze_path("orders"))
    items.write.mode("append").partitionBy("dt").parquet(bronze_path("order_items"))
    print(f"[orders] batch={batch_id} rows={header.count()}")


def write_status_batch(batch: DataFrame, batch_id: int) -> None:
    if batch.isEmpty():
        return
    parsed = (
        with_ingest_meta(batch)
        .withColumn("_raw", F.col("value").cast("string"))
        .withColumn("j", F.from_json(F.col("_raw"), STATUS_SCHEMA))
        .select("j.*", "_raw", "_kafka_topic", "_kafka_partition", "_kafka_offset", "_kafka_ts", "_ingested_at")
        # partition ตามวันของ event (ไม่ใช่วันบิล) — late event ของเมื่อวานจะไปอยู่ partition วันนี้
        # นี่คือเหตุผลที่ fct_orders ต้อง lookback หลายวัน
        .withColumn("dt", F.substring(F.col("event_ts"), 1, 10))
    )
    parsed.write.mode("append").partitionBy("dt").parquet(bronze_path("order_status_events"))
    print(f"[status] batch={batch_id} rows={parsed.count()}")


def main() -> None:
    spark = build_spark("kinda-stream-bronze")
    spark.sparkContext.setLogLevel("WARN")

    (
        read_topic(spark, TOPIC_ORDERS).writeStream
        .foreachBatch(write_orders_batch)
        .option("checkpointLocation", checkpoint_path("stream_bronze", "orders"))
        .trigger(processingTime=TRIGGER)
        .queryName("bronze_orders")
        .start()
    )
    (
        read_topic(spark, TOPIC_STATUS).writeStream
        .foreachBatch(write_status_batch)
        .option("checkpointLocation", checkpoint_path("stream_bronze", "order_status_events"))
        .trigger(processingTime=TRIGGER)
        .queryName("bronze_status")
        .start()
    )
    print(f"streaming → {bronze_path('*')}  trigger={TRIGGER}")
    spark.streams.awaitAnyTermination()


if __name__ == "__main__":
    main()
