"""สร้างข้อมูล "ระบบรอบข้าง" (ERP ต้นทุน, settlement ของ platform) จากบิลที่อยู่ใน bronze จริง

ใช้ในโหมด daily/weekly (หลังจาก Kafka → Spark เขียน bronze แล้ว) ต่างจาก backfill ที่สร้างทุกอย่างพร้อมกัน
เหตุผล: ต้นทุนและ settlement ต้องสอดคล้องกับบิลที่ "ขายไปจริง" ไม่ใช่บิลที่สุ่มใหม่

    python -m kinda_sim.derive costs --date 2026-11-01
    python -m kinda_sim.derive settlements --start 2026-10-27 --end 2026-11-02
"""
from __future__ import annotations

import argparse
import random
from datetime import date, datetime, timedelta

import duckdb

from .catalog import load_catalog
from .costs import daily_costs, hq_supply_invoice
from .orders import DayBatch
from .settlements import build_settlements
from .writers import lake_root, write_partition


def _con() -> duckdb.DuckDBPyConnection:
    con = duckdb.connect()
    if lake_root().startswith("gs://"):
        con.execute("install httpfs; load httpfs;")
    return con


def _glob(table: str, d_from: date, d_to: date) -> str:
    """อ่านเฉพาะ partition ที่ต้องการ (partition pruning ด้วย hive_partitioning + filter dt)"""
    return (f"(select * from read_parquet('{lake_root()}/bronze/{table}/*/*.parquet', hive_partitioning=true, union_by_name=true) "
            f"where cast(dt as date) between date '{d_from}' and date '{d_to}')")


def derive_costs(d: date, seed: int | None = None) -> int:
    cat = load_catalog()
    con = _con()
    # status events ของบิลวันนั้นอาจมาใน partition วันถัดไป (late) → อ่านเผื่อ 1 วัน
    orders = con.execute(f"select order_id, branch_id, net_amount_thb from {_glob('orders', d, d)}").fetchall()
    items = con.execute(f"select order_id, product_id, qty from {_glob('order_items', d, d)}").fetchall()
    events = con.execute(
        f"select order_id, status from {_glob('order_status_events', d, d + timedelta(days=1))} "
        f"where order_id in (select order_id from {_glob('orders', d, d)})"
    ).fetchall()

    rows_out = []
    for branch in cat.branches:
        batch = DayBatch()
        batch.orders = [{"order_id": o, "net_amount_thb": n} for o, b, n in orders if b == branch.branch_id]
        ids = {o["order_id"] for o in batch.orders}
        batch.order_items = [{"order_id": o, "product_id": p, "qty": q} for o, p, q in items if o in ids]
        batch.status_events = [{"order_id": o, "status": s} for o, s in events if o in ids]
        rng = random.Random(f"{seed or cat.sim['history']['random_seed']}:{branch.branch_id}:{d}")
        rows_out += daily_costs(cat, branch, d, batch, rng)
    write_partition("branch_daily_costs", d.isoformat(), rows_out)

    # สิ้นเดือน → ใบแจ้งหนี้ HQ จากต้นทุนวัตถุดิบทั้งเดือน
    if (d + timedelta(days=1)).month != d.month:
        first = d.replace(day=1)
        month_ing = con.execute(
            f"select branch_id, sum(amount_thb) from {_glob('branch_daily_costs', first, d)} "
            f"where cost_type = 'ingredients' group by 1"
        ).fetchall()
        invoices = []
        rng = random.Random(f"inv:{d}")
        for branch in cat.branches:
            amt = next((a for b, a in month_ing if b == branch.branch_id), 0.0)
            inv = hq_supply_invoice(cat, branch, d.year, d.month, float(amt), rng)
            if inv:
                invoices.append(inv)
        write_partition("hq_supply_invoices", d.isoformat(), invoices)
    return len(rows_out)


def derive_settlements(start: date, end: date, seed: int | None = None) -> tuple[int, int]:
    cat = load_catalog()
    con = _con()
    rows = con.execute(f"""
        with o as (select * from {_glob('orders', start, end)} where channel = 'delivery'),
             done as (
                select order_id, min(event_ts) as completed_ts
                from {_glob('order_status_events', start, end + timedelta(days=1))}
                where status = 'completed' group by 1)
        select o.order_id, o.branch_id, o.platform_id, o.platform_order_ref, cast(o.order_date as date),
               done.completed_ts, o.gross_amount_thb, o.merchant_funded_discount_thb, o.platform_funded_discount_thb
        from o join done using (order_id)
    """).fetchall()
    delivery = [{
        "order_id": r[0], "branch_id": r[1], "platform_id": r[2], "platform_order_ref": r[3], "order_date": r[4],
        "completed_ts": datetime.fromisoformat(str(r[5])), "gross_amount_thb": r[6],
        "merchant_funded_discount_thb": r[7], "platform_funded_discount_thb": r[8],
        "merchant_net_thb": round(r[6] - r[7], 2),
    } for r in rows]
    rng = random.Random(f"stm:{seed or start}")
    statements, lines = build_settlements(cat, delivery, start, end, rng)
    for s in statements:
        write_partition("platform_settlements", s["paid_at"], [s])
        write_partition("platform_settlement_lines", s["paid_at"], [ln for ln in lines if ln["statement_id"] == s["statement_id"]])
    return len(statements), len(lines)


def main() -> None:
    ap = argparse.ArgumentParser()
    sub = ap.add_subparsers(dest="cmd", required=True)
    c = sub.add_parser("costs"); c.add_argument("--date", required=True)
    s = sub.add_parser("settlements"); s.add_argument("--start", required=True); s.add_argument("--end", required=True)
    a = ap.parse_args()
    if a.cmd == "costs":
        n = derive_costs(date.fromisoformat(a.date))
        print(f"wrote {n} cost rows for {a.date}")
    else:
        n_s, n_l = derive_settlements(date.fromisoformat(a.start), date.fromisoformat(a.end))
        print(f"wrote {n_s} statements / {n_l} lines")


if __name__ == "__main__":
    main()
