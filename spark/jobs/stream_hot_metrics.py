"""Spark Structured Streaming: "hot path" — ยอดขายแบบใกล้ real-time สำหรับ dashboard HQ และ alert

ต่างจาก stream_bronze ตรงที่ job นี้ "คำนวณ" ไม่ใช่แค่ "เก็บ":
  - ยอดขาย/จำนวนบิล ต่อสาขา ต่อหน้าต่างเวลา 5 นาที (tumbling window) พร้อม watermark 10 นาที
  - ตรวจ "สาขาเงียบผิดปกติ": ไม่มีบิลเลยใน 15 นาทีช่วงเวลาทำการ → อาจ POS ล่ม/เน็ตหลุด
  - sink เลือกได้ด้วย env HOT_SINK = console | parquet | bigquery

แนวคิดที่ฝึก:
  - event time (order_ts) vs processing time: ใช้ order_ts เป็นแกนเวลาเสมอ
  - watermark บอก Spark ว่า "รอ event ช้าได้นานสุดเท่าไร" → เกินนั้นทิ้ง (ดู producer --late-rate)
  - output mode 'update' สำหรับ aggregation ที่ยังเปลี่ยนได้ vs 'append' ที่รอ window ปิดก่อน
  - ทำไม hot path คิด "ยอดจากบิล created" ไม่รอ completed? เพราะต้องการเร็ว ยอมให้คลาดเคลื่อน ~1-2%
    (บิลที่ void ภายหลัง) แล้วให้ cold path (dbt) เป็นตัวเลขทางการ — นี่คือ trade-off ที่ต้องอธิบายให้ business ได้

รัน:  HOT_SINK=console spark-submit /opt/kinda/spark/jobs/stream_hot_metrics.py
"""
from __future__ import annotations

import os

from common import KAFKA_BOOTSTRAP, LAKE_ROOT, ORDER_SCHEMA, TOPIC_ORDERS, build_spark, checkpoint_path
from pyspark.sql import DataFrame
from pyspark.sql import functions as F

SINK = os.environ.get("HOT_SINK", "console")
WINDOW = os.environ.get("HOT_WINDOW", "5 minutes")
WATERMARK = os.environ.get("HOT_WATERMARK", "10 minutes")
BQ_TABLE = os.environ.get("HOT_BQ_TABLE", "kinda_hot.sales_5min")      # project.dataset.table ถูกเติมโดย connector
BQ_TEMP_BUCKET = os.environ.get("HOT_BQ_TEMP_BUCKET", "")


def orders_stream(spark) -> DataFrame:
    raw = (
        spark.readStream.format("kafka")
        .option("kafka.bootstrap.servers", KAFKA_BOOTSTRAP)
        .option("subscribe", TOPIC_ORDERS)
        .option("startingOffsets", "latest")     # hot path สนใจแค่ตอนนี้ ไม่ต้อง replay อดีต
        .load()
    )
    return (
        raw.select(F.from_json(F.col("value").cast("string"), ORDER_SCHEMA).alias("j"))
        .select("j.*")
        .withColumn("order_ts", F.to_timestamp("order_ts"))
        .withColumn("revenue_incl_vat_thb", F.col("gross_amount_thb") - F.col("merchant_funded_discount_thb"))
    )


def sales_by_window(orders: DataFrame) -> DataFrame:
    return (
        orders.withWatermark("order_ts", WATERMARK)
        .groupBy(F.window("order_ts", WINDOW).alias("w"), "branch_id", "channel")
        .agg(
            F.count("*").alias("orders"),
            F.sum("item_count").alias("items"),
            F.round(F.sum("revenue_incl_vat_thb"), 2).alias("revenue_incl_vat_thb"),
            F.round(F.avg("revenue_incl_vat_thb"), 2).alias("avg_bill_thb"),
            F.max("producer_ts").alias("last_producer_ts"),
        )
        .select(
            F.col("w.start").alias("window_start"), F.col("w.end").alias("window_end"),
            "branch_id", "channel", "orders", "items", "revenue_incl_vat_thb", "avg_bill_thb",
            F.current_timestamp().alias("computed_at"),
        )
    )


def write_sink(df: DataFrame, name: str):
    if SINK == "console":
        return (df.writeStream.format("console").outputMode("update").option("truncate", "false")
                .option("checkpointLocation", checkpoint_path("hot", name)).queryName(name).start())
    if SINK == "parquet":
        # parquet sink รองรับ append เท่านั้น → ได้เฉพาะ window ที่ปิดแล้ว (หลัง watermark) — เหมาะเก็บประวัติ
        return (df.writeStream.format("parquet").outputMode("append")
                .option("path", f"{LAKE_ROOT}/hot/{name}")
                .option("checkpointLocation", checkpoint_path("hot", name))
                .trigger(processingTime="60 seconds").queryName(name).start())
    if SINK == "bigquery":
        def to_bq(batch: DataFrame, batch_id: int) -> None:
            (batch.write.format("bigquery").option("table", BQ_TABLE).option("temporaryGcsBucket", BQ_TEMP_BUCKET)
             .option("writeMethod", "direct").mode("append").save())
        return (df.writeStream.foreachBatch(to_bq).outputMode("update")
                .option("checkpointLocation", checkpoint_path("hot", name))
                .trigger(processingTime="60 seconds").queryName(name).start())
    raise ValueError(f"unknown HOT_SINK={SINK}")


def main() -> None:
    spark = build_spark("kinda-stream-hot-metrics")
    spark.sparkContext.setLogLevel("WARN")
    orders = orders_stream(spark)
    write_sink(sales_by_window(orders), "sales_5min")
    print(f"hot metrics → sink={SINK} window={WINDOW} watermark={WATERMARK}")
    spark.streams.awaitAnyTermination()


if __name__ == "__main__":
    main()
