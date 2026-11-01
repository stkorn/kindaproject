"""DAG หลัก: ปิดยอดรายวัน → ต้นทุน → dbt → data quality gate → แจ้งเตือน

รันทุกวัน 01:30 (Asia/Bangkok) สำหรับ "เมื่อวาน" (data_interval_start)
  1. wait_bronze_orders     รอให้ partition dt=เมื่อวาน ของ bronze/orders มีไฟล์ (Spark streaming เขียนไว้)
  2. compact_bronze         รวมไฟล์เล็กจาก streaming ให้เหลือไฟล์เดียวต่อ partition
  3. derive_daily_costs     สร้างต้นทุนรายวันจาก ERP-lite (จำลอง) อิงบิลจริง
  4. dbt_source_freshness   bronze สดพอไหม (เตือนถ้าเกิน 36 ชม.)
  5. dbt_build              seed + run + test  (incremental: fct_orders re-process ย้อน 3 วัน)
  6. publish_daily_summary  สรุปยอดเมื่อวานเป็นข้อความ → XCom/Slack

แนวคิดที่ฝึก: idempotent (รันซ้ำวันเดิมได้ผลเหมือนเดิม), data-aware (sensor รอข้อมูล ไม่ใช่รอเวลา),
                 backfill ด้วย `airflow dags backfill`, การแยก compute (Spark/dbt) ออกจาก orchestrator
"""
from __future__ import annotations

import os
from datetime import timedelta

import pendulum
from airflow.providers.standard.operators.bash import BashOperator
from airflow.providers.standard.sensors.python import PythonSensor
from airflow.sdk import dag, task

LAKE_ROOT = os.environ.get("KINDA_LAKE_ROOT", "/opt/kinda/data/lake")
DBT_DIR = os.environ.get("KINDA_DBT_DIR", "/opt/kinda/dbt/kinda_finance")
DBT_TARGET = os.environ.get("DBT_TARGET", "dev_duckdb")
SPARK_MASTER = os.environ.get("SPARK_MASTER", "spark://spark-master:7077")
SPARK_JOBS = os.environ.get("KINDA_SPARK_JOBS", "/opt/kinda/spark/jobs")
GENERATOR_DIR = os.environ.get("KINDA_GENERATOR_DIR", "/opt/kinda/generator")

DBT_ENV = {
    "DBT_PROFILES_DIR": DBT_DIR,
    "DBT_TARGET": DBT_TARGET,
    "KINDA_LAKE_ROOT": LAKE_ROOT,
    "KINDA_DUCKDB_PATH": os.environ.get("KINDA_DUCKDB_PATH", "/opt/kinda/data/kinda.duckdb"),
    "GCP_PROJECT": os.environ.get("GCP_PROJECT", ""),
    "GOOGLE_APPLICATION_CREDENTIALS": os.environ.get("GOOGLE_APPLICATION_CREDENTIALS", ""),
}

default_args = {
    "owner": "data-platform",
    "retries": 2,
    "retry_delay": timedelta(minutes=5),
    "email_on_failure": False,
}


def _partition_has_files(table: str, ds: str) -> bool:
    """ตรวจว่า bronze/<table>/dt=<ds>/ มีไฟล์ parquet อย่างน้อย 1 ไฟล์ (รองรับทั้ง local และ gs://)"""
    import fsspec

    fs, path = fsspec.core.url_to_fs(f"{LAKE_ROOT}/bronze/{table}/dt={ds}/")
    try:
        return any(f.endswith(".parquet") for f in fs.ls(path))
    except FileNotFoundError:
        return False


@dag(
    dag_id="kinda_daily_finance",
    schedule="30 1 * * *",
    start_date=pendulum.datetime(2026, 11, 1, tz="Asia/Bangkok"),
    catchup=False,
    max_active_runs=1,
    default_args=default_args,
    tags=["kinda", "finance", "daily"],
    doc_md=__doc__,
)
def kinda_daily_finance():
    # ds = วันที่ของ data interval (เมื่อวาน) ในรูป YYYY-MM-DD
    wait_bronze_orders = PythonSensor(
        task_id="wait_bronze_orders",
        python_callable=lambda ds, **_: _partition_has_files("orders", ds),
        poke_interval=300,
        timeout=60 * 60 * 6,
        mode="reschedule",            # ปล่อย worker slot ระหว่างรอ
    )

    compact_bronze = BashOperator(
        task_id="compact_bronze",
        bash_command=(
            f"spark-submit --master {SPARK_MASTER} "
            "--packages com.google.cloud.bigdataoss:gcs-connector:hadoop3-2.2.21 "
            f"{SPARK_JOBS}/compact_bronze.py --date {{{{ ds }}}} "
            "--tables orders,order_items,order_status_events"
        ),
        env={**os.environ, "KINDA_LAKE_ROOT": LAKE_ROOT},
    )

    derive_daily_costs = BashOperator(
        task_id="derive_daily_costs",
        bash_command=f"cd {GENERATOR_DIR} && python -m kinda_sim.derive costs --date {{{{ ds }}}}",
        env={**os.environ, "KINDA_LAKE_ROOT": LAKE_ROOT},
    )

    dbt_source_freshness = BashOperator(
        task_id="dbt_source_freshness",
        bash_command=f"cd {DBT_DIR} && dbt source freshness --target {DBT_TARGET} || true",   # warn-only
        env={**os.environ, **DBT_ENV},
    )

    dbt_build = BashOperator(
        task_id="dbt_build",
        bash_command=(
            f"cd {DBT_DIR} && dbt deps -q && "
            f"dbt build --target {DBT_TARGET} --select tag:finance+ --exclude fct_franchise_royalty_monthly "
            "--fail-fast"
        ),
        env={**os.environ, **DBT_ENV},
    )

    @task
    def publish_daily_summary(ds: str) -> str:
        """ดึงยอดเมื่อวานจาก mart แล้วสร้างข้อความสรุป (ต่อ Slack/LINE Notify ได้ใน exercise)"""
        if DBT_TARGET == "dev_duckdb":
            import duckdb
            con = duckdb.connect(DBT_ENV["KINDA_DUCKDB_PATH"], read_only=True)
            rows = con.execute(
                "select branch_id, sum(orders_completed), round(sum(revenue_incl_vat_thb)) "
                "from main_marts.fct_sales_daily where sales_date = ? group by 1 order by 1", [ds]).fetchall()
        else:
            from google.cloud import bigquery
            client = bigquery.Client(project=DBT_ENV["GCP_PROJECT"])
            rows = [tuple(r.values()) for r in client.query(
                f"select branch_id, sum(orders_completed), round(sum(revenue_incl_vat_thb)) "
                f"from `{DBT_ENV['GCP_PROJECT']}.kinda_marts.fct_sales_daily` where sales_date = '{ds}' "
                "group by 1 order by 1").result()]
        lines = [f"📊 Kinda ยอดขาย {ds}"] + [f"  {b}: {int(n):,} บิล  ฿{rev:,.0f}" for b, n, rev in rows]
        total = sum(r[2] for r in rows)
        lines.append(f"  รวม ฿{total:,.0f}")
        msg = "\n".join(lines)
        print(msg)
        return msg

    wait_bronze_orders >> compact_bronze >> derive_daily_costs >> dbt_source_freshness >> dbt_build >> publish_daily_summary()


kinda_daily_finance()
