"""DAG รายเดือน: ปิดงบ → คำนวณ royalty → ออกไฟล์ใบแจ้งหนี้แฟรนไชส์ → P&L รายสาขา/HQ

รันวันที่ 1 ของเดือน 06:00 (หลัง daily DAG ของวันสิ้นเดือนเสร็จ) สำหรับเดือนก่อนหน้า
Output: <LAKE_ROOT>/exports/royalty/<YYYY-MM>/royalty_invoices.csv และ pnl_by_branch.csv
"""
from __future__ import annotations

import os
from datetime import timedelta

import pendulum
from airflow.providers.standard.operators.bash import BashOperator
from airflow.providers.standard.sensors.external_task import ExternalTaskSensor
from airflow.sdk import dag, task

LAKE_ROOT = os.environ.get("KINDA_LAKE_ROOT", "/opt/kinda/data/lake")
DBT_DIR = os.environ.get("KINDA_DBT_DIR", "/opt/kinda/dbt/kinda_finance")
DBT_TARGET = os.environ.get("DBT_TARGET", "dev_duckdb")
DBT_ENV = {
    "DBT_PROFILES_DIR": DBT_DIR, "DBT_TARGET": DBT_TARGET, "KINDA_LAKE_ROOT": LAKE_ROOT,
    "KINDA_DUCKDB_PATH": os.environ.get("KINDA_DUCKDB_PATH", "/opt/kinda/data/kinda.duckdb"),
    "GCP_PROJECT": os.environ.get("GCP_PROJECT", ""),
}


@dag(
    dag_id="kinda_monthly_royalty",
    schedule="0 6 1 * *",
    start_date=pendulum.datetime(2026, 11, 1, tz="Asia/Bangkok"),
    catchup=False,
    default_args={"owner": "finance", "retries": 1, "retry_delay": timedelta(minutes=15)},
    tags=["kinda", "finance", "monthly", "franchise"],
    doc_md=__doc__,
)
def kinda_monthly_royalty():
    # รอให้ daily DAG ของวันสิ้นเดือน (รัน 01:30 วันที่ 1) เสร็จก่อน
    wait_daily_close = ExternalTaskSensor(
        task_id="wait_daily_close",
        external_dag_id="kinda_daily_finance",
        external_task_id="dbt_build",
        execution_delta=timedelta(hours=4, minutes=30),   # 06:00 − 01:30
        mode="reschedule",
        timeout=60 * 60 * 6,
    )

    dbt_month_close = BashOperator(
        task_id="dbt_month_close",
        bash_command=(
            f"cd {DBT_DIR} && dbt build --target {DBT_TARGET} "
            "--select fct_franchise_royalty_monthly+ fct_branch_pnl_monthly+ fct_hq_pnl_monthly"
        ),
        env={**os.environ, **DBT_ENV},
    )

    @task
    def export_invoices(data_interval_start=None) -> str:
        """ส่งออก CSV ใบแจ้งหนี้ royalty และ P&L ของเดือนก่อนหน้า (ให้ฝ่ายบัญชีนำเข้าระบบบัญชี)"""
        import duckdb
        ym = data_interval_start.strftime("%Y-%m")
        out_dir = f"{LAKE_ROOT}/exports/royalty/{ym}"
        os.makedirs(out_dir, exist_ok=True)
        con = duckdb.connect(DBT_ENV["KINDA_DUCKDB_PATH"], read_only=True)
        con.execute(f"""
            copy (select invoice_id, branch_id, branch_name, franchisee_id, franchisee_name, year_month,
                         net_sales_ex_vat_thb, royalty_pct, royalty_due_thb, is_minimum_applied, marketing_fee_thb,
                         total_fee_ex_vat_thb, vat_thb, total_invoice_thb, due_date
                  from main_marts.fct_franchise_royalty_monthly where year_month = '{ym}' order by branch_id)
            to '{out_dir}/royalty_invoices.csv' (header, delimiter ',')
        """)
        con.execute(f"""
            copy (select * from main_marts.fct_branch_pnl_monthly where year_month = '{ym}' order by branch_id)
            to '{out_dir}/pnl_by_branch.csv' (header, delimiter ',')
        """)
        n = con.execute(f"select count(*) from main_marts.fct_franchise_royalty_monthly where year_month = '{ym}'").fetchone()[0]
        print(f"exported {n} royalty invoices for {ym} → {out_dir}")
        return out_dir

    wait_daily_close >> dbt_month_close >> export_invoices()


kinda_monthly_royalty()
