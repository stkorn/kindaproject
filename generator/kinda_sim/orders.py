"""สร้างบิลขาย (orders), รายการสินค้า (order_items) และ event สถานะ (order_status_events) ของ 1 สาขา 1 วัน

ข้อสังเกตเชิง data engineering ที่ตั้งใจใส่ไว้ให้ฝึก:
- order header มี status = 'created' เสมอ  → สถานะสุดท้าย (completed/voided/cancelled) ต้องไปหาจาก status events
  (เหมือน POS จริงที่ส่ง event ตามลำดับเวลา ไม่ได้รู้อนาคต)
- ราคาสินค้าใน order_items เป็น snapshot ณ วันขาย → ถ้าปรับราคา ต้องใช้ SCD2 ใน dim_product เพื่อ reconcile
- ไม่มี unit_cost ใน POS event → COGS ต้อง join กับ dim_product ใน dbt
- delivery order มี platform_order_ref แยกจาก order_id → ใช้ reconcile กับ settlement
"""
from __future__ import annotations

import random
import uuid
from dataclasses import dataclass, field
from datetime import date, datetime, timedelta
from typing import Any

from .catalog import Branch, Catalog, Platform, Product
from .patterns import draw_order_times, expected_orders, poisson


@dataclass
class DayBatch:
    orders: list[dict[str, Any]] = field(default_factory=list)
    order_items: list[dict[str, Any]] = field(default_factory=list)
    status_events: list[dict[str, Any]] = field(default_factory=list)
    # ใช้ภายใน: delivery orders ที่ completed → ป้อนให้ settlement generator
    delivery_for_settlement: list[dict[str, Any]] = field(default_factory=list)


def _r2(x: float) -> float:
    return round(x + 1e-9, 2)


def _pick_products(cat: Catalog, channel: str, rng: random.Random) -> list[tuple[Product, int]]:
    cfg = cat.sim["basket"][channel]
    n_lines = rng.choices(range(cfg["min_lines"], cfg["max_lines"] + 1),
                          weights=[55, 30, 10, 5][: cfg["max_lines"] - cfg["min_lines"] + 1])[0]
    breads = cat.products_in("bread")
    drinks = cat.products_in("drink")
    lines: dict[str, int] = {}

    # อย่างน้อย 1 รายการเป็นขนมปัง (ร้านขนมปัง)
    n_bread = max(1, n_lines - (1 if rng.random() < cfg["drink_attach_rate"] else 0))
    for _ in range(n_bread):
        p = rng.choices(breads, weights=[b.popularity for b in breads])[0]
        qty = 1 if p.subcategory == "bundle" else rng.choices(range(1, cfg["bread_qty_max"] + 1),
                                                                weights=[52, 28, 11, 5, 2, 1, 1, 1][: cfg["bread_qty_max"]])[0]
        lines[p.product_id] = lines.get(p.product_id, 0) + qty
    n_drink = n_lines - n_bread
    for _ in range(n_drink):
        p = rng.choices(drinks, weights=[d.popularity for d in drinks])[0]
        lines[p.product_id] = lines.get(p.product_id, 0) + rng.choices([1, 2, 3], weights=[70, 24, 6])[0]
    return [(cat.product(pid), q) for pid, q in lines.items()]


def _pick_platform(cat: Catalog, rng: random.Random) -> Platform:
    return rng.choices(cat.platforms, weights=[p.share_of_delivery for p in cat.platforms])[0]


def _promo_for(cat: Catalog, d: date, channel: str, rng: random.Random):
    for promo in cat.promotions:
        if promo.is_active(d, channel) and rng.random() < promo.probability:
            return promo
    return None


def generate_day(cat: Catalog, branch: Branch, d: date, rng: random.Random, seq_start: int = 1) -> DayBatch:
    """สร้างข้อมูลทั้งวันของสาขาเดียว"""
    batch = DayBatch()
    if d < branch.opened_date:
        return batch

    lam = expected_orders(cat, branch, d, rng)
    n_total = poisson(lam, rng)
    n_delivery = sum(1 for _ in range(n_total) if rng.random() < branch.delivery_share)
    n_walk = n_total - n_delivery

    times = [(t, "walk_in") for t in draw_order_times(cat, "walk_in", n_walk, d, rng)] + \
            [(t, "delivery") for t in draw_order_times(cat, "delivery", n_delivery, d, rng)]
    times.sort()

    pay_cfg = cat.sim["payment_methods"]["walk_in"]
    fee_cfg = cat.sim["payment_fees"]
    seq = seq_start

    for ts, channel in times:
        order_id = f"{branch.branch_id}-{d:%Y%m%d}-{seq:04d}"
        seq += 1
        lines = _pick_products(cat, channel, rng)
        gross = 0.0
        items = []
        for ln, (p, qty) in enumerate(lines, start=1):
            price = p.price_on(d)
            line_gross = _r2(price * qty)
            gross += line_gross
            items.append({
                "order_id": order_id,
                "line_no": ln,
                "product_id": p.product_id,
                "product_name": p.product_name,   # POS ส่งชื่อมาด้วย (denormalized) — ฝึกเลือกว่าจะเชื่อใคร
                "qty": qty,
                "unit_price_thb": price,
                "line_gross_thb": line_gross,
            })
        gross = _r2(gross)

        promo = _promo_for(cat, d, channel, rng)
        discount = _r2(gross * promo.discount_value) if promo else 0.0

        platform: Platform | None = None
        platform_ref = None
        platform_funded = 0.0
        merchant_funded = discount
        if channel == "delivery":
            platform = _pick_platform(cat, rng)
            # 12 หลักสุ่ม → พื้นที่ 1e12 กัน collision (10 หลักเคยชนกันจริงที่ ~160k ออเดอร์ = birthday paradox)
            platform_ref = f"{platform.platform_id[:2]}{rng.randrange(10**11, 10**12)}"
            if promo:
                platform_funded = _r2(discount * platform.promo_platform_funded_pct)
                merchant_funded = _r2(discount - platform_funded)
            sub_channel = platform.platform_id
            payment_method = "platform"
        else:
            sub_channel = "dine_in" if rng.random() < 0.3 else "takeaway"
            payment_method = rng.choices(list(pay_cfg), weights=list(pay_cfg.values()))[0]

        net = _r2(gross - discount)                       # ลูกค้าจ่ายจริง
        merchant_net = _r2(gross - merchant_funded)       # รายได้ที่ร้านรับรู้ (รวม VAT)
        payment_fee = _r2(net * fee_cfg.get(payment_method, 0.0))

        order = {
            "event_id": str(uuid.uuid4()),
            "order_id": order_id,
            "branch_id": branch.branch_id,
            "order_ts": ts.isoformat(timespec="seconds"),
            "order_date": d.isoformat(),
            "channel": channel,
            "sub_channel": sub_channel,
            "platform_id": platform.platform_id if platform else None,
            "platform_order_ref": platform_ref,
            "promo_code": promo.promo_code if promo else None,
            "item_count": sum(q for _, q in lines),
            "gross_amount_thb": gross,
            "discount_amount_thb": discount,
            "platform_funded_discount_thb": platform_funded,
            "merchant_funded_discount_thb": merchant_funded,
            "net_amount_thb": net,
            "payment_method": payment_method,
            "payment_fee_thb": payment_fee,
            "status": "created",
            "source_system": "PLATFORM-API" if platform else "POS-v2",
            "schema_version": 1,
        }
        batch.orders.append(order)
        batch.order_items.extend(items)

        # ---------- status events ----------
        def ev(status: str, at: datetime, reason: str | None = None, order_id: str = order_id) -> dict[str, Any]:
            return {
                "event_id": str(uuid.uuid4()),
                "order_id": order_id,
                "branch_id": branch.branch_id,
                "status": status,
                "event_ts": at.isoformat(timespec="seconds"),
                "reason": reason,
            }

        batch.status_events.append(ev("created", ts))
        if channel == "walk_in":
            if rng.random() < cat.sim["void_rate"]:
                batch.status_events.append(ev("voided", ts + timedelta(minutes=rng.randint(1, 15)),
                                              rng.choice(["customer_changed_mind", "cashier_error", "duplicate"])))
            else:
                batch.status_events.append(ev("completed", ts + timedelta(seconds=rng.randint(20, 240))))
        else:
            prep_lo, prep_hi = cat.sim["delivery_prep_minutes"]
            accepted_at = ts + timedelta(seconds=rng.randint(15, 120))
            batch.status_events.append(ev("accepted", accepted_at))
            if rng.random() < cat.sim["delivery_cancel_rate"]:
                batch.status_events.append(ev("cancelled", accepted_at + timedelta(minutes=rng.randint(2, 20)),
                                              rng.choice(["rider_unavailable", "customer_cancel", "out_of_stock"])))
            else:
                ready_at = accepted_at + timedelta(minutes=rng.randint(prep_lo, prep_hi))
                batch.status_events.append(ev("ready_for_pickup", ready_at))
                completed_at = ready_at + timedelta(minutes=rng.randint(10, 40))
                batch.status_events.append(ev("completed", completed_at))
                assert platform is not None
                batch.delivery_for_settlement.append({
                    "order_id": order_id,
                    "branch_id": branch.branch_id,
                    "platform_id": platform.platform_id,
                    "platform_order_ref": platform_ref,
                    "order_date": d,
                    "completed_ts": completed_at,
                    "gross_amount_thb": gross,
                    "merchant_funded_discount_thb": merchant_funded,
                    "platform_funded_discount_thb": platform_funded,
                    "merchant_net_thb": merchant_net,
                })
    return batch
