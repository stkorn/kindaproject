"""ใบแจ้งยอดโอนเงิน (settlement statement) จาก delivery platform

ของจริง: Grab/LINE MAN/ShopeeFood ส่งไฟล์สรุปทุกรอบ (7 หรือ 14 วัน) ว่าจ่ายเงินให้ร้านเท่าไร
แยกตามออเดอร์ ร้านต้อง "กระทบยอด" (reconcile) กับบิลใน POS ของตัวเอง

สูตรต่อออเดอร์:
  merchant_net   = gross − merchant_funded_discount
  commission     = merchant_net × gp_pct
  commission_vat = commission × 7%
  net_payout     = merchant_net − commission − commission_vat

Noise ที่ใส่เพื่อฝึก reconciliation (อัตราตั้งใน delivery_platforms.yaml):
  - missing: ออเดอร์หาย ไม่ถูกจ่าย           → ร้านต้องเปิดเคสตาม
  - mismatch: ยอดต่างกันเล็กน้อย               → หา root cause (ปัดเศษ / คิดคอมผิด)
  - late adjustment: จ่ายเพิ่ม/หักในรอบถัดไป    → ต้อง match ข้าม statement
  - duplicate: จ่ายซ้ำ                         → ต้องคืนเงิน platform
"""
from __future__ import annotations

import random
from collections import defaultdict
from datetime import date, timedelta
from typing import Any

from .catalog import Catalog, Platform


def _r2(x: float) -> float:
    return round(x + 1e-9, 2)


def _cycles(start: date, end: date, cycle_days: int):
    """แบ่งช่วงวันเป็นรอบตัดยอด เริ่มต้นที่ start"""
    cur = start
    while cur <= end:
        nxt = min(end, cur + timedelta(days=cycle_days - 1))
        yield cur, nxt
        cur = nxt + timedelta(days=1)


def build_settlements(cat: Catalog, delivery_orders: list[dict[str, Any]], start: date, end: date,
                      rng: random.Random) -> tuple[list[dict[str, Any]], list[dict[str, Any]]]:
    """คืน (statements, statement_lines)"""
    noise = cat.settlement_noise
    by_platform: dict[str, list[dict[str, Any]]] = defaultdict(list)
    for o in delivery_orders:
        by_platform[o["platform_id"]].append(o)

    statements: list[dict[str, Any]] = []
    lines: list[dict[str, Any]] = []
    carry_adjustments: dict[str, list[dict[str, Any]]] = defaultdict(list)  # platform → adj lines รอรอบถัดไป

    for platform in cat.platforms:
        orders = sorted(by_platform.get(platform.platform_id, []), key=lambda o: o["order_date"])
        idx = 0
        for p_start, p_end in _cycles(start, end, platform.settlement_cycle_days):
            stmt_id = f"STM-{platform.platform_id}-{p_start:%Y%m%d}"
            paid_at = p_end + timedelta(days=platform.settlement_lag_days)
            stmt_lines: list[dict[str, Any]] = []

            # adjustments ที่ค้างจากรอบก่อน
            for adj in carry_adjustments.pop(platform.platform_id, []):
                adj["statement_id"] = stmt_id
                stmt_lines.append(adj)

            while idx < len(orders) and orders[idx]["order_date"] <= p_end:
                o = orders[idx]
                idx += 1
                r = rng.random()
                if r < noise["missing_order_rate"]:
                    continue  # platform ลืมจ่าย
                line = _line_for(platform, o, stmt_id, cat)
                r2 = rng.random()
                if r2 < noise["amount_mismatch_rate"]:
                    delta = rng.choice([-3.0, -1.0, -0.5, 0.5, 1.0, 2.0])
                    line["net_payout_thb"] = _r2(line["net_payout_thb"] + delta)
                    line["line_type"] = "payout_adjusted"
                elif r2 < noise["amount_mismatch_rate"] + noise["late_adjustment_rate"]:
                    # รอบนี้จ่ายขาด → รอบหน้าจ่ายเพิ่ม
                    short = _r2(line["net_payout_thb"] * 0.15)
                    line["net_payout_thb"] = _r2(line["net_payout_thb"] - short)
                    adj = dict(line)
                    adj.update({"line_type": "adjustment", "gross_amount_thb": 0.0, "merchant_funded_discount_thb": 0.0,
                                "commission_thb": 0.0, "commission_vat_thb": 0.0, "net_payout_thb": short,
                                "note": "late adjustment for short payment"})
                    carry_adjustments[platform.platform_id].append(adj)
                elif r2 < noise["amount_mismatch_rate"] + noise["late_adjustment_rate"] + noise["duplicate_rate"]:
                    dup = dict(line)
                    dup["line_type"] = "duplicate_payout"
                    stmt_lines.append(dup)
                stmt_lines.append(line)

            if not stmt_lines:
                continue
            total = _r2(sum(l["net_payout_thb"] for l in stmt_lines))
            statements.append({
                "statement_id": stmt_id,
                "platform_id": platform.platform_id,
                "period_start": p_start.isoformat(),
                "period_end": p_end.isoformat(),
                "paid_at": paid_at.isoformat(),
                "line_count": len(stmt_lines),
                "total_payout_thb": total,
                "currency": "THB",
                "file_name": f"{platform.platform_id.lower()}_settlement_{p_start:%Y%m%d}_{p_end:%Y%m%d}.csv",
            })
            lines.extend(stmt_lines)
    return statements, lines


def _line_for(platform: Platform, o: dict[str, Any], stmt_id: str, cat: Catalog) -> dict[str, Any]:
    merchant_net = o["merchant_net_thb"]
    commission = _r2(merchant_net * platform.gp_pct)
    commission_vat = _r2(commission * platform.gp_vat_pct)
    payout = _r2(merchant_net - commission - commission_vat)
    return {
        "statement_id": stmt_id,
        "platform_id": platform.platform_id,
        "platform_order_ref": o["platform_order_ref"],
        "merchant_branch_code": o["branch_id"],          # platform เรียกสาขาด้วย code ของเขา (ตรงกับเราเพื่อความง่าย)
        "order_date": o["order_date"].isoformat(),
        "line_type": "payout",
        "gross_amount_thb": o["gross_amount_thb"],
        "merchant_funded_discount_thb": o["merchant_funded_discount_thb"],
        "platform_funded_discount_thb": o["platform_funded_discount_thb"],
        "commission_pct": platform.gp_pct,
        "commission_thb": commission,
        "commission_vat_thb": commission_vat,
        "net_payout_thb": payout,
        "note": None,
    }
