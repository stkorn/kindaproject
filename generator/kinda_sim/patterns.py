"""สูตรคำนวณ "วันนี้สาขานี้ควรมีกี่บิล" และกระจายบิลลงชั่วโมงต่างๆ

แนวคิด: expected_orders = base × size_factor × seasonality(region, month)
                          × dow × special_day × growth(t) × noise
จากนั้นสุ่มจำนวนจริงด้วย Poisson เพื่อให้มีความแปรปรวนธรรมชาติ
"""
from __future__ import annotations

import math
import random
from datetime import date, datetime, timedelta

from .catalog import Branch, Catalog


def expected_orders(cat: Catalog, branch: Branch, d: date, rng: random.Random) -> float:
    sim = cat.sim
    base = float(sim["base_orders_per_day"])
    season = sim["seasonality"][branch.region][d.month - 1]
    dow = sim["dow_profile"][d.weekday()]

    special = 1.0
    for sd in sim.get("special_days", []):
        sd_date = sd["date"] if isinstance(sd["date"], date) else date.fromisoformat(str(sd["date"]))
        if sd_date == d and (sd.get("region") in (None, branch.region)):
            special *= float(sd["multiplier"])

    # growth: linear ramp across history window
    start = date.fromisoformat(str(sim["history"]["start_date"]))
    end = date.fromisoformat(str(sim["history"]["end_date"]))
    frac = (d - start).days / max(1, (end - start).days)
    growth = 1.0 + float(sim["annual_growth_rate"]) * frac

    # ร้านเปิดใหม่ 90 วันแรกยอดยังไม่เต็ม (ramp-up)
    days_open = (d - branch.opened_date).days
    ramp = min(1.0, 0.55 + 0.45 * days_open / 90) if days_open >= 0 else 0.0

    noise = max(0.5, rng.gauss(1.0, float(sim["daily_noise_sd"])))
    return base * branch.size_factor * season * dow * special * growth * ramp * noise


def poisson(lam: float, rng: random.Random) -> int:
    """Knuth's algorithm — พอสำหรับ lambda ระดับร้อย"""
    if lam <= 0:
        return 0
    if lam > 500:  # normal approximation
        return max(0, round(rng.gauss(lam, math.sqrt(lam))))
    L = math.exp(-lam)
    k, p = 0, 1.0
    while True:
        k += 1
        p *= rng.random()
        if p <= L:
            return k - 1


def draw_order_times(cat: Catalog, channel: str, n: int, d: date, rng: random.Random) -> list[datetime]:
    """สุ่ม timestamp ของ n บิลตามโปรไฟล์รายชั่วโมงของช่องทางนั้น"""
    sim = cat.sim
    open_h = int(sim["open_hour"])
    weights = sim["hourly_profile"][channel]
    hours = list(range(open_h, open_h + len(weights)))
    picked = rng.choices(hours, weights=weights, k=n)
    out = []
    for h in picked:
        minute = rng.random() * 60
        ts = datetime(d.year, d.month, d.day, h) + timedelta(minutes=minute)
        out.append(ts)
    out.sort()
    return out
