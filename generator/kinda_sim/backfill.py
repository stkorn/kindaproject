"""CLI: สร้างข้อมูลประวัติย้อนหลังทั้งหมดลง data lake (bronze layer)

ตัวอย่าง:
    python -m kinda_sim.backfill                       # ใช้ช่วงวันจาก config/simulation.yaml
    python -m kinda_sim.backfill --start 2026-10-01 --end 2026-10-31
    KINDA_LAKE_ROOT=gs://kinda-lake-dev python -m kinda_sim.backfill

ผลลัพธ์ (ตาราง bronze):
    orders, order_items, order_status_events, branch_daily_costs      partition ตาม dt = วันขาย/วันต้นทุน
    platform_settlements, platform_settlement_lines                   partition ตาม dt = paid_at
    hq_supply_invoices                                                partition ตาม dt = invoice_date
"""
from __future__ import annotations

import argparse
import random
import time
from collections import defaultdict
from datetime import date, timedelta

from .catalog import load_catalog
from .costs import daily_costs, hq_supply_invoice
from .orders import generate_day
from .settlements import build_settlements
from .writers import write_partition


def daterange(start: date, end: date):
    cur = start
    while cur <= end:
        yield cur
        cur += timedelta(days=1)


def run(start: date, end: date, seed: int, quiet: bool = False) -> dict[str, int]:
    cat = load_catalog()
    rng = random.Random(seed)
    stats: dict[str, int] = defaultdict(int)
    delivery_pool = []
    month_ingredients: dict[tuple[str, int, int], float] = defaultdict(float)
    t0 = time.time()

    for d in daterange(start, end):
        dt = d.isoformat()
        day_orders, day_items, day_events, day_costs = [], [], [], []
        for branch in cat.branches:
            # seed ต่อ (สาขา, วัน) → regenerate วันเดียวได้ผลเหมือนเดิม (idempotent backfill)
            brng = random.Random(f"{seed}:{branch.branch_id}:{dt}")
            batch = generate_day(cat, branch, d, brng)
            costs = daily_costs(cat, branch, d, batch, brng)
            day_orders += batch.orders
            day_items += batch.order_items
            day_events += batch.status_events
            day_costs += costs
            delivery_pool += batch.delivery_for_settlement
            for c in costs:
                if c["cost_type"] == "ingredients":
                    month_ingredients[(branch.branch_id, d.year, d.month)] += c["amount_thb"]

        write_partition("orders", dt, day_orders)
        write_partition("order_items", dt, day_items)
        write_partition("order_status_events", dt, day_events)
        write_partition("branch_daily_costs", dt, day_costs)
        stats["orders"] += len(day_orders)
        stats["order_items"] += len(day_items)
        stats["order_status_events"] += len(day_events)
        stats["branch_daily_costs"] += len(day_costs)

        # สิ้นเดือน → ออกใบแจ้งหนี้ HQ
        nxt = d + timedelta(days=1)
        if nxt.month != d.month or d == end:
            invoices = []
            for branch in cat.branches:
                inv = hq_supply_invoice(cat, branch, d.year, d.month,
                                        month_ingredients.get((branch.branch_id, d.year, d.month), 0.0), rng)
                if inv:
                    invoices.append(inv)
            write_partition("hq_supply_invoices", dt, invoices)
            stats["hq_supply_invoices"] += len(invoices)

        if not quiet and d.day == 1:
            print(f"  {dt}  cumulative orders={stats['orders']:,}  ({time.time()-t0:0.1f}s)")

    # settlements สร้างตอนจบ เพราะต้องรู้ทุกออเดอร์ในรอบ
    statements, lines = build_settlements(cat, delivery_pool, start, end, rng)
    by_paid: dict[str, list] = defaultdict(list)
    for s in statements:
        by_paid[s["paid_at"]].append(s)
    line_by_stmt: dict[str, list] = defaultdict(list)
    for ln in lines:
        line_by_stmt[ln["statement_id"]].append(ln)
    for paid_at, stmts in by_paid.items():
        write_partition("platform_settlements", paid_at, stmts)
        write_partition("platform_settlement_lines", paid_at, [ln for s in stmts for ln in line_by_stmt[s["statement_id"]]])
    stats["platform_settlements"] = len(statements)
    stats["platform_settlement_lines"] = len(lines)

    if not quiet:
        print(f"done in {time.time()-t0:0.1f}s")
        for k, v in stats.items():
            print(f"  {k:28s} {v:>10,}")
    return dict(stats)


def main() -> None:
    cat = load_catalog()
    h = cat.sim["history"]
    ap = argparse.ArgumentParser(description="Backfill Kinda bronze data")
    ap.add_argument("--start", default=str(h["start_date"]))
    ap.add_argument("--end", default=str(h["end_date"]))
    ap.add_argument("--seed", type=int, default=int(h["random_seed"]))
    ap.add_argument("--quiet", action="store_true")
    a = ap.parse_args()
    run(date.fromisoformat(a.start), date.fromisoformat(a.end), a.seed, a.quiet)


if __name__ == "__main__":
    main()
