"""สร้าง dbt seeds (CSV) จาก config/*.yaml เพื่อให้ "แหล่งความจริงเดียว" (single source of truth) อยู่ที่ config

รัน:  python scripts/build_seeds.py
ผล:   dbt/kinda_finance/seeds/*.csv  (ถูก commit ลง git ด้วย เพื่อให้ dbt seed ใช้ได้โดยไม่ต้องรันสคริปต์)
"""
from __future__ import annotations

import csv
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "generator"))

from kinda_sim.catalog import load_catalog

SEEDS = ROOT / "dbt" / "kinda_finance" / "seeds"


def write(name: str, rows: list[dict]) -> None:
    SEEDS.mkdir(parents=True, exist_ok=True)
    path = SEEDS / f"{name}.csv"
    with open(path, "w", newline="", encoding="utf-8") as fh:
        w = csv.DictWriter(fh, fieldnames=list(rows[0].keys()))
        w.writeheader()
        w.writerows(rows)
    print(f"wrote {path.relative_to(ROOT)} ({len(rows)} rows)")


def main() -> None:
    cat = load_catalog()
    write("seed_branches", [{
        "branch_id": b.branch_id, "branch_name": b.branch_name, "province": b.province, "region": b.region,
        "ownership": b.ownership, "franchisee_id": b.franchisee_id or "", "opened_date": b.opened_date.isoformat(),
        "monthly_rent_thb": b.monthly_rent_thb, "staff_count": b.staff_count,
    } for b in cat.branches])
    write("seed_franchisees", [{
        "franchisee_id": f["franchisee_id"], "franchisee_name": f["franchisee_name"],
        "contact_province": f["contact_province"],
    } for f in cat.franchisees])
    write("seed_products", [{
        "product_id": p.product_id, "product_name": p.product_name, "category": p.category,
        "subcategory": p.subcategory, "unit_cost_thb": p.unit_cost_thb,
    } for p in cat.products])
    write("seed_product_prices", [{
        "product_id": p.product_id, "effective_from": pp.effective_from.isoformat(), "price_thb": pp.price_thb,
    } for p in cat.products for pp in p.price_history])
    write("seed_franchise_terms", [{
        "franchisee_id": t.franchisee_id, "branch_id": t.branch_id, "contract_start": t.contract_start.isoformat(),
        "contract_end": t.contract_end.isoformat(), "royalty_pct": t.royalty_pct,
        "marketing_fee_pct": t.marketing_fee_pct, "min_royalty_thb": t.min_royalty_thb,
        "payment_due_day": t.payment_due_day,
    } for t in cat.franchise_terms])
    write("seed_delivery_platforms", [{
        "platform_id": p.platform_id, "platform_name": p.platform_name, "gp_pct": p.gp_pct,
        "gp_vat_pct": p.gp_vat_pct, "settlement_cycle_days": p.settlement_cycle_days,
        "settlement_lag_days": p.settlement_lag_days, "promo_platform_funded_pct": p.promo_platform_funded_pct,
    } for p in cat.platforms])
    write("seed_promotions", [{
        "promo_code": p.promo_code, "description": p.description, "discount_value": p.discount_value,
        "channels": "|".join(p.channels), "active_from": p.active_from.isoformat(), "active_to": p.active_to.isoformat(),
    } for p in cat.promotions])
    fees = cat.sim["payment_fees"]
    write("seed_payment_fees", [{"payment_method": k, "fee_pct": v} for k, v in fees.items()] + [{"payment_method": "platform", "fee_pct": 0.0}])


if __name__ == "__main__":
    main()
