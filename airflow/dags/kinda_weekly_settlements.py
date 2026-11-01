"""DAG รายสัปดาห์: รับไฟล์ settlement จาก delivery platform → bronze → dbt reconciliation → รายงานส่วนต่าง

ของจริง: ดาวน์โหลด CSV จาก merchant portal (Grab/LINE MAN/Shopee) หรือรับทางอีเมล แล้ววางลง landing bucket
โปรเจคนี้: จำลองด้วย kinda_sim.derive settlements ซึ่งอ่านบิล delivery ที่ completed แล้วสร้าง statement ตามรอบ

รันทุกวันจันทร์ 03:00 สำหรับสัปดาห์ก่อนหน้า (จันทร์–อาทิตย์)
"""
from __future__ import annotations

import os
from datetime import timedelta

import pendulum
from airflow.providers.standard.operators.bash import BashOperator
from airflow.sdk import dag, task

LAKE_ROOT = os.environ.get("KINDA_LAKE_ROOT", "/opt/kinda/data/lake")
DBT_DIR = os.environ.get("KINDA_DBT_DIR", "/opt/kinda/dbt/kinda_finance")
DBT_TARGET = os.environ.get("DBT_TARGET", "dev_duckdb")
GENERATOR_DIR = os.environ.get("KINDA_GENERATOR_DIR", "/opt/kinda/generator")
DBT_ENV = {
    "DBT_PROFILES_DIR": DBT_DIR, "DBT_TARGET": DBT_TARGET, "KINDA_LAKE_ROOT": LAKE_ROOT,
    "KINDA_DUCKDB_PATH": os.environ.get("KINDA_DUCKDB_PATH", "/opt/kinda/data/kinda.duckdb"),
    "GCP_PROJECT": os.environ.get("GCP_PROJECT", ""),
}


@dag(
    dag_id="kinda_weekly_settlements",
    schedule="0 3 * * 1",
    start_date=pendulum.datetime(2026, 11, 2, tz="Asia/Bangkok"),
    catchup=False,
    default_args={"owner": "finance-ops", "retries": 1, "retry_delay": timedelta(minutes=10)},
    tags=["kinda", "finance", "weekly", "reconciliation"],
    doc_md=__doc__,
)
def kinda_weekly_settlements():
    # data_interval_start = จันทร์ของสัปดาห์ก่อน, data_interval_end = จันทร์นี้ → ช่วง [start, end-1]
    land_settlement_files = BashOperator(
        task_id="land_settlement_files",
        bash_command=(
            f"cd {GENERATOR_DIR} && python -m kinda_sim.derive settlements "
            "--start {{ data_interval_start | ds }} "
            "--end {{ (data_interval_end - macros.timedelta(days=1)) | ds }}"
        ),
        env={**os.environ, "KINDA_LAKE_ROOT": LAKE_ROOT},
    )

    dbt_reconcile = BashOperator(
        task_id="dbt_reconcile",
        bash_command=(
            f"cd {DBT_DIR} && dbt build --target {DBT_TARGET} "
            "--select stg_platform__settlements stg_platform__settlement_lines fct_delivery_reconciliation+ "
        ),
        env={**os.environ, **DBT_ENV},
    )

    @task
    def report_exceptions(data_interval_start=None) -> dict:
        """รายการที่ต้องให้คนตาม: missing / mismatch / duplicate ของสัปดาห์นั้น → ส่งทีมบัญชี"""
        import duckdb
        ym = data_interval_start.strftime("%Y-%m")
        con = duckdb.connect(DBT_ENV["KINDA_DUCKDB_PATH"], read_only=True)
        rows = con.execute("""
            select platform_id, recon_status, count(*) n, round(sum(variance_thb), 2) variance
            from main_marts.fct_delivery_reconciliation
            where strftime(order_date, '%Y-%m') = ? and recon_status not in ('matched','matched_after_adjustment','pending_settlement')
            group by 1, 2 order by 1, 2
        """, [ym]).fetchall()
        for r in rows:
            print(f"  {r[0]:8s} {r[1]:24s} {r[2]:6,d}  variance ฿{r[3]:,.2f}")
        return {"month": ym, "exceptions": [list(r) for r in rows]}

    land_settlement_files >> dbt_reconcile >> report_exceptions()


kinda_weekly_settlements()
