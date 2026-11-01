"""DAG เฝ้าระวัง streaming ทุก 15 นาทีช่วงเวลาทำการ: bronze ยังมีไฟล์ใหม่เข้ามาไหม? สาขาไหนเงียบ?

ถ้า Spark job ตายหรือ Kafka ล่ม สิ่งแรกที่สังเกตได้คือ "ไม่มีไฟล์ใหม่ใน bronze/orders/dt=วันนี้" เกิน N นาที
ของจริงจะใช้ Prometheus/Grafana alert จาก Spark metrics แต่ตรวจจากปลายทาง (data) แบบนี้จับปัญหาได้ครบกว่า
"""
from __future__ import annotations

import os
from datetime import UTC, datetime, timedelta

import pendulum
from airflow.sdk import dag, task

LAKE_ROOT = os.environ.get("KINDA_LAKE_ROOT", "/opt/kinda/data/lake")
STALE_MINUTES = int(os.environ.get("KINDA_STALE_MINUTES", "20"))


@dag(
    dag_id="kinda_streaming_health",
    schedule="*/15 7-20 * * *",
    start_date=pendulum.datetime(2026, 11, 1, tz="Asia/Bangkok"),
    catchup=False,
    max_active_runs=1,
    default_args={"owner": "data-platform", "retries": 0},
    tags=["kinda", "monitoring", "streaming"],
    doc_md=__doc__,
)
def kinda_streaming_health():
    @task
    def check_bronze_freshness() -> dict:
        import fsspec
        today = pendulum.now("Asia/Bangkok").to_date_string()
        fs, path = fsspec.core.url_to_fs(f"{LAKE_ROOT}/bronze/orders/dt={today}/")
        try:
            files = fs.ls(path, detail=True)
        except FileNotFoundError:
            files = []
        if not files:
            raise RuntimeError(f"ยังไม่มีไฟล์ bronze/orders สำหรับ {today} — Spark streaming ทำงานอยู่ไหม?")
        latest = max(f.get("mtime") or f.get("LastModified") or datetime.now(UTC) for f in files)
        if isinstance(latest, (int, float)):
            latest = datetime.fromtimestamp(latest, tz=UTC)
        age_min = (datetime.now(UTC) - latest).total_seconds() / 60
        print(f"latest bronze file age = {age_min:0.1f} min ({len(files)} files today)")
        if age_min > STALE_MINUTES:
            raise RuntimeError(f"bronze stale {age_min:0.0f} นาที (> {STALE_MINUTES}) — ตรวจ Spark/Kafka")
        return {"files": len(files), "age_min": round(age_min, 1)}

    @task
    def check_silent_branches() -> list[str]:
        """สาขาที่ไม่มีบิลเลยใน 45 นาทีล่าสุด ระหว่างเวลาเปิด → น่าสงสัยว่า POS ล่ม"""
        import duckdb
        today = pendulum.now("Asia/Bangkok").to_date_string()
        con = duckdb.connect()
        rows = con.execute(f"""
            select branch_id, max(cast(order_ts as timestamp)) last_ts
            from read_parquet('{LAKE_ROOT}/bronze/orders/dt={today}/*.parquet', union_by_name=true)
            group by 1
        """).fetchall()
        now = pendulum.now("Asia/Bangkok").naive()
        silent = [b for b, ts in rows if ts is not None and (now - ts) > timedelta(minutes=45)]
        for b in silent:
            print(f"⚠️  {b} ไม่มีบิล 45+ นาที")
        return silent

    check_bronze_freshness() >> check_silent_branches()


kinda_streaming_health()
