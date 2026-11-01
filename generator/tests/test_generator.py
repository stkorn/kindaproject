"""Unit tests ของ data generator — รันด้วย `make test-gen`"""
import random
from datetime import date

import pytest

from kinda_sim.catalog import load_catalog
from kinda_sim.orders import generate_day
from kinda_sim.patterns import expected_orders, poisson
from kinda_sim.settlements import build_settlements


@pytest.fixture(scope="module")
def cat():
    return load_catalog()


def test_catalog_integrity(cat):
    assert len(cat.branches) == 5
    assert {b.province for b in cat.branches} == {"เชียงใหม่", "กรุงเทพมหานคร", "ชุมพร"}
    assert sum(1 for b in cat.branches if b.ownership == "FRANCHISE") == 4
    for b in cat.branches:
        if b.ownership == "FRANCHISE":
            assert cat.term_for(b.branch_id) is not None, f"{b.branch_id} ไม่มีสัญญา franchise"
    for p in cat.products:
        assert p.unit_cost_thb < p.price_on(date(2026, 6, 1)), f"{p.product_id} ต้นทุนสูงกว่าราคาขาย"


def test_price_history_scd(cat):
    hok = cat.product("BRD-HOK")
    assert hok.price_on(date(2026, 4, 30)) == 42
    assert hok.price_on(date(2026, 5, 1)) == 45


def test_expected_orders_in_range(cat):
    rng = random.Random(1)
    for b in cat.branches:
        lam = expected_orders(cat, b, date(2026, 6, 10), rng)
        assert 80 < lam < 450, f"{b.branch_id}: {lam}"


def test_generate_day_is_deterministic(cat):
    b = cat.branch("BKK01")
    a = generate_day(cat, b, date(2026, 6, 10), random.Random("x"))
    c = generate_day(cat, b, date(2026, 6, 10), random.Random("x"))
    assert [o["order_id"] for o in a.orders] == [o["order_id"] for o in c.orders]
    assert sum(o["gross_amount_thb"] for o in a.orders) == sum(o["gross_amount_thb"] for o in c.orders)


def test_order_amounts_consistent(cat):
    b = cat.branch("CNX01")
    batch = generate_day(cat, b, date(2026, 2, 14), random.Random(7))
    items_by_order = {}
    for it in batch.order_items:
        items_by_order.setdefault(it["order_id"], 0.0)
        items_by_order[it["order_id"]] += it["line_gross_thb"]
    for o in batch.orders:
        assert abs(items_by_order[o["order_id"]] - o["gross_amount_thb"]) < 0.01
        assert abs(o["gross_amount_thb"] - o["discount_amount_thb"] - o["net_amount_thb"]) < 0.01
        assert abs(o["platform_funded_discount_thb"] + o["merchant_funded_discount_thb"] - o["discount_amount_thb"]) < 0.01
        if o["channel"] == "delivery":
            assert o["platform_id"] and o["platform_order_ref"]
        else:
            assert o["platform_id"] is None


def test_every_order_has_terminal_or_open_status(cat):
    b = cat.branch("CPN01")
    batch = generate_day(cat, b, date(2026, 3, 3), random.Random(3))
    by_order = {}
    for e in batch.status_events:
        by_order.setdefault(e["order_id"], []).append(e["status"])
    for o in batch.orders:
        statuses = by_order[o["order_id"]]
        assert statuses[0] == "created"
        assert statuses[-1] in {"completed", "voided", "cancelled"}


def test_branch_not_open_yet_has_no_orders(cat):
    b = cat.branch("CPN01")  # เปิด 2025-03-10
    assert generate_day(cat, b, date(2025, 1, 1), random.Random(0)).orders == []


def test_settlement_math(cat):
    plat = cat.platforms[0]
    orders = [{
        "order_id": "X-1", "branch_id": "BKK01", "platform_id": plat.platform_id, "platform_order_ref": "R1",
        "order_date": date(2026, 6, 1), "completed_ts": None, "gross_amount_thb": 100.0,
        "merchant_funded_discount_thb": 0.0, "platform_funded_discount_thb": 0.0, "merchant_net_thb": 100.0,
    }]
    # ปิด noise เพื่อทดสอบสูตร
    cat.settlement_noise = {k: 0.0 for k in cat.settlement_noise}
    stmts, lines = build_settlements(cat, orders, date(2026, 6, 1), date(2026, 6, 7), random.Random(0))
    assert len(stmts) == 1 and len(lines) == 1
    ln = lines[0]
    expected = round(100 * (1 - plat.gp_pct * (1 + plat.gp_vat_pct)), 2)
    assert abs(ln["net_payout_thb"] - expected) < 0.011


def test_poisson_mean():
    rng = random.Random(42)
    xs = [poisson(200, rng) for _ in range(2000)]
    assert 195 < sum(xs) / len(xs) < 205
