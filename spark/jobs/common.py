"""ของใช้ร่วมของ Spark jobs: SparkSession, schema ของ Kafka message, path helper

ทำไมต้องประกาศ schema เอง ไม่ใช้ inferSchema?
  - Structured Streaming อนุมาน schema จาก stream ไม่ได้ (ไม่รู้ว่าข้อมูลอนาคตเป็นอย่างไร)
  - schema ชัดเจน = contract ระหว่าง producer กับ consumer; ถ้า POS เปลี่ยน field จะ fail เสียงดังแทนที่จะเงียบๆ ใส่ null
"""
from __future__ import annotations

import os

from pyspark.sql import SparkSession
from pyspark.sql import types as T

LAKE_ROOT = os.environ.get("KINDA_LAKE_ROOT", "/opt/kinda/data/lake")
CHECKPOINT_ROOT = os.environ.get("KINDA_CHECKPOINT_ROOT", f"{LAKE_ROOT}/_checkpoints")
KAFKA_BOOTSTRAP = os.environ.get("KAFKA_BOOTSTRAP", "kafka:29092")
TOPIC_ORDERS = os.environ.get("KAFKA_TOPIC_ORDERS", "pos.orders.v1")
TOPIC_STATUS = os.environ.get("KAFKA_TOPIC_STATUS", "pos.order_status.v1")


def build_spark(app_name: str) -> SparkSession:
    builder = (
        SparkSession.builder.appName(app_name)
        # Kafka connector เวอร์ชันต้องตรงกับ Spark (3.5.x) และ Scala (2.12)
        # gcs-connector: เขียน gs:// ได้ (ใช้ตอน deploy GCP)
        .config("spark.jars.packages",
                "org.apache.spark:spark-sql-kafka-0-10_2.12:3.5.1,"
                "com.google.cloud.bigdataoss:gcs-connector:hadoop3-2.2.21")
        .config("spark.sql.session.timeZone", "Asia/Bangkok")
        .config("spark.sql.shuffle.partitions", os.environ.get("SPARK_SHUFFLE_PARTITIONS", "8"))
        .config("spark.sql.streaming.schemaInference", "false")
        # เขียน Parquet ไฟล์เล็กๆ ทุก micro-batch → ต้องมี compaction job ภายหลัง (ดู docs/04)
        .config("spark.sql.parquet.compression.codec", "snappy")
    )
    if LAKE_ROOT.startswith("gs://"):
        builder = (
            builder.config("spark.hadoop.fs.gs.impl", "com.google.cloud.hadoop.fs.gcs.GoogleHadoopFileSystem")
            .config("spark.hadoop.fs.AbstractFileSystem.gs.impl", "com.google.cloud.hadoop.fs.gcs.GoogleHadoopFS")
            .config("spark.hadoop.google.cloud.auth.service.account.enable", "true")
        )
    return builder.getOrCreate()


# ---------- Schemas (ต้องตรงกับ generator/kinda_sim/orders.py) ----------
ORDER_ITEM_SCHEMA = T.StructType([
    T.StructField("order_id", T.StringType()),
    T.StructField("line_no", T.IntegerType()),
    T.StructField("product_id", T.StringType()),
    T.StructField("product_name", T.StringType()),
    T.StructField("qty", T.IntegerType()),
    T.StructField("unit_price_thb", T.DoubleType()),
    T.StructField("line_gross_thb", T.DoubleType()),
])

ORDER_SCHEMA = T.StructType([
    T.StructField("event_id", T.StringType(), False),
    T.StructField("order_id", T.StringType(), False),
    T.StructField("branch_id", T.StringType(), False),
    T.StructField("order_ts", T.StringType(), False),
    T.StructField("order_date", T.StringType(), False),
    T.StructField("channel", T.StringType()),
    T.StructField("sub_channel", T.StringType()),
    T.StructField("platform_id", T.StringType()),
    T.StructField("platform_order_ref", T.StringType()),
    T.StructField("promo_code", T.StringType()),
    T.StructField("item_count", T.IntegerType()),
    T.StructField("gross_amount_thb", T.DoubleType()),
    T.StructField("discount_amount_thb", T.DoubleType()),
    T.StructField("platform_funded_discount_thb", T.DoubleType()),
    T.StructField("merchant_funded_discount_thb", T.DoubleType()),
    T.StructField("net_amount_thb", T.DoubleType()),
    T.StructField("payment_method", T.StringType()),
    T.StructField("payment_fee_thb", T.DoubleType()),
    T.StructField("status", T.StringType()),
    T.StructField("source_system", T.StringType()),
    T.StructField("schema_version", T.IntegerType()),
    T.StructField("producer_ts", T.StringType()),
    T.StructField("items", T.ArrayType(ORDER_ITEM_SCHEMA)),
])

STATUS_SCHEMA = T.StructType([
    T.StructField("event_id", T.StringType(), False),
    T.StructField("order_id", T.StringType(), False),
    T.StructField("branch_id", T.StringType(), False),
    T.StructField("status", T.StringType(), False),
    T.StructField("event_ts", T.StringType(), False),
    T.StructField("reason", T.StringType()),
    T.StructField("late_arrival", T.BooleanType()),
    T.StructField("producer_ts", T.StringType()),
])


def bronze_path(table: str) -> str:
    return f"{LAKE_ROOT}/bronze/{table}"


def checkpoint_path(job: str, table: str) -> str:
    return f"{CHECKPOINT_ROOT}/{job}/{table}"
