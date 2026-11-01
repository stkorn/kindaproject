"""ต้นทุนรายวันของสาขา และใบแจ้งหนี้วัตถุดิบจาก HQ

ตาราง branch_daily_costs (1 แถวต่อ cost_type ต่อสาขาต่อวัน):
  cost_type ∈ {ingredients, labor, rent, utilities}
  - ingredients  = theoretical COGS (จาก dim_product.unit_cost × qty ที่ขายได้จริง) × (1 + waste) × jitter
                   → ใน dbt จะเปรียบเทียบ actual vs theoretical COGS ได้ (variance analysis)
  - labor        = staff × ค่าแรงรายวัน + ผู้จัดการ
  - rent         = ค่าเช่ารายเดือน / จำนวนวันในเดือน
  - utilities    = ค่าคงที่รายวัน + % ของรายได้

ตาราง hq_supply_invoices (รายเดือน เฉพาะสาขา FRANCHISE):
  HQ ขายวัตถุดิบหลักให้ ~60% ของ ingredient cost บวก markup → เป็นรายได้ของ HQ และต้นทุนของแฟรนไชส์
"""
from __future__ import annotations

import calendar
import random
from datetime import date
from typing import Any

from .catalog import Branch, Catalog
from .orders import DayBatch


def daily_costs(cat: Catalog, branch: Branch, d: date, batch: DayBatch, rng: random.Random) -> list[dict[str, Any]]:
    if d < branch.opened_date:
        return []
    sim = cat.sim

    # theoretical COGS จากสินค้าที่ "completed" เท่านั้น (ของที่ void ไปก็ยังเสียวัตถุดิบ แต่เราคิดง่ายๆ ก่อน)
    completed = {e["order_id"] for e in batch.status_events if e["status"] == "completed"}
    theo = 0.0
    for it in batch.order_items:
        if it["order_id"] in completed:
            theo += cat.product(it["product_id"]).unit_cost_thb * it["qty"]
    lo, hi = sim["waste_rate_range"]
    waste = rng.uniform(lo, hi)
    ingredients = round(theo * (1 + waste) * rng.uniform(0.96, 1.04), 2)

    labor_cfg = sim["labor"]
    labor = branch.staff_count * labor_cfg["daily_wage_staff"] + labor_cfg["managers_per_branch"] * labor_cfg["daily_wage_manager"]
    # วันเสาร์-อาทิตย์เรียกพาร์ทไทม์เพิ่ม 1 คน
    if d.weekday() >= 5:
        labor += labor_cfg["daily_wage_staff"]

    days_in_month = calendar.monthrange(d.year, d.month)[1]
    rent = round(branch.monthly_rent_thb / days_in_month, 2)

    revenue = sum(o["net_amount_thb"] for o in batch.orders if o["order_id"] in completed)
    util_cfg = sim["utilities"]
    utilities = round(util_cfg["base_per_day"] + revenue * util_cfg["pct_of_revenue"], 2)

    rows = []
    for cost_type, amount in (("ingredients", ingredients), ("labor", float(labor)), ("rent", rent), ("utilities", utilities)):
        rows.append({
            "branch_id": branch.branch_id,
            "cost_date": d.isoformat(),
            "cost_type": cost_type,
            "amount_thb": amount,
            "currency": "THB",
            "source_system": "ERP-lite",
        })
    return rows


def hq_supply_invoice(cat: Catalog, branch: Branch, year: int, month: int,
                      month_ingredient_cost: float, rng: random.Random) -> dict[str, Any] | None:
    """ออกใบแจ้งหนี้วัตถุดิบจาก HQ ให้แฟรนไชส์ ณ สิ้นเดือน"""
    if branch.ownership != "FRANCHISE" or month_ingredient_cost <= 0:
        return None
    last_day = calendar.monthrange(year, month)[1]
    base = month_ingredient_cost * 0.60
    amount = round(base * (1 + cat.hq_supply_markup_pct), 2)
    return {
        "invoice_id": f"HQINV-{year}{month:02d}-{branch.branch_id}",
        "branch_id": branch.branch_id,
        "franchisee_id": branch.franchisee_id,
        "invoice_date": date(year, month, last_day).isoformat(),
        "period_month": f"{year}-{month:02d}",
        "amount_before_vat_thb": amount,
        "vat_thb": round(amount * cat.vat_rate, 2),
        "amount_total_thb": round(amount * (1 + cat.vat_rate), 2),
        "due_date": date(year, month, last_day).replace(day=min(last_day, 25)).isoformat(),
        "status": rng.choices(["paid", "paid", "paid", "overdue"], weights=[80, 10, 5, 5])[0],
    }
