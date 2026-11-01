"""โหลดและตรวจสอบ config ธุรกิจจาก /config/*.yaml ให้เป็น dataclass ที่ใช้ง่าย"""
from __future__ import annotations

import os
from dataclasses import dataclass, field
from datetime import date
from pathlib import Path
from typing import Any

import yaml

CONFIG_DIR = Path(os.environ.get("KINDA_CONFIG_DIR", Path(__file__).resolve().parents[2] / "config"))


def _load(name: str) -> dict[str, Any]:
    with open(CONFIG_DIR / name, encoding="utf-8") as fh:
        return yaml.safe_load(fh)


def _to_date(v: Any) -> date:
    return v if isinstance(v, date) else date.fromisoformat(str(v))


@dataclass(frozen=True)
class Branch:
    branch_id: str
    branch_name: str
    province: str
    region: str
    ownership: str
    franchisee_id: str | None
    opened_date: date
    size_factor: float
    delivery_share: float
    monthly_rent_thb: float
    staff_count: int


@dataclass(frozen=True)
class PricePoint:
    effective_from: date
    price_thb: float


@dataclass(frozen=True)
class Product:
    product_id: str
    product_name: str
    category: str
    subcategory: str
    unit_cost_thb: float
    popularity: float
    price_history: tuple[PricePoint, ...]

    def price_on(self, d: date) -> float:
        """ราคาที่มีผล ณ วันที่ d (ใช้ price_history ล่าสุดที่ไม่เกินวันนั้น)"""
        price = self.price_history[0].price_thb
        for pp in self.price_history:
            if pp.effective_from <= d:
                price = pp.price_thb
        return price


@dataclass(frozen=True)
class Promotion:
    promo_code: str
    description: str
    discount_value: float
    channels: tuple[str, ...]
    active_from: date
    active_to: date
    probability: float

    def is_active(self, d: date, channel: str) -> bool:
        return self.active_from <= d <= self.active_to and channel in self.channels


@dataclass(frozen=True)
class FranchiseTerm:
    franchisee_id: str
    branch_id: str
    contract_start: date
    contract_end: date
    royalty_pct: float
    marketing_fee_pct: float
    min_royalty_thb: float
    payment_due_day: int


@dataclass(frozen=True)
class Platform:
    platform_id: str
    platform_name: str
    gp_pct: float
    gp_vat_pct: float
    settlement_cycle_days: int
    settlement_lag_days: int
    promo_platform_funded_pct: float
    share_of_delivery: float


@dataclass
class Catalog:
    branches: list[Branch]
    franchisees: list[dict[str, Any]]
    products: list[Product]
    promotions: list[Promotion]
    franchise_terms: list[FranchiseTerm]
    platforms: list[Platform]
    settlement_noise: dict[str, float]
    vat_rate: float
    hq_supply_markup_pct: float
    sim: dict[str, Any] = field(default_factory=dict)

    # ---------- helpers ----------
    def branch(self, branch_id: str) -> Branch:
        return next(b for b in self.branches if b.branch_id == branch_id)

    def product(self, product_id: str) -> Product:
        return next(p for p in self.products if p.product_id == product_id)

    def products_in(self, category: str) -> list[Product]:
        return [p for p in self.products if p.category == category]

    def term_for(self, branch_id: str) -> FranchiseTerm | None:
        return next((t for t in self.franchise_terms if t.branch_id == branch_id), None)


def load_catalog() -> Catalog:
    b = _load("branches.yaml")
    m = _load("menu.yaml")
    f = _load("franchise_terms.yaml")
    d = _load("delivery_platforms.yaml")
    s = _load("simulation.yaml")

    branches = [
        Branch(
            branch_id=x["branch_id"],
            branch_name=x["branch_name"],
            province=x["province"],
            region=x["region"],
            ownership=x["ownership"],
            franchisee_id=x.get("franchisee_id"),
            opened_date=_to_date(x["opened_date"]),
            size_factor=float(x["size_factor"]),
            delivery_share=float(x["delivery_share"]),
            monthly_rent_thb=float(x["monthly_rent_thb"]),
            staff_count=int(x["staff_count"]),
        )
        for x in b["branches"]
    ]
    products = [
        Product(
            product_id=x["product_id"],
            product_name=x["product_name"],
            category=x["category"],
            subcategory=x["subcategory"],
            unit_cost_thb=float(x["unit_cost_thb"]),
            popularity=float(x["popularity"]),
            price_history=tuple(
                sorted(
                    (PricePoint(_to_date(pp["effective_from"]), float(pp["price_thb"])) for pp in x["price_history"]),
                    key=lambda pp: pp.effective_from,
                )
            ),
        )
        for x in m["products"]
    ]
    promotions = [
        Promotion(
            promo_code=x["promo_code"],
            description=x["description"],
            discount_value=float(x["discount_value"]),
            channels=tuple(x["channel"]),
            active_from=_to_date(x["active_from"]),
            active_to=_to_date(x["active_to"]),
            probability=float(x["probability"]),
        )
        for x in m.get("promotions", [])
    ]
    terms = [
        FranchiseTerm(
            franchisee_id=x["franchisee_id"],
            branch_id=x["branch_id"],
            contract_start=_to_date(x["contract_start"]),
            contract_end=_to_date(x["contract_end"]),
            royalty_pct=float(x["royalty_pct"]),
            marketing_fee_pct=float(x["marketing_fee_pct"]),
            min_royalty_thb=float(x["min_royalty_thb"]),
            payment_due_day=int(x["payment_due_day"]),
        )
        for x in f["franchise_terms"]
    ]
    platforms = [
        Platform(
            platform_id=x["platform_id"],
            platform_name=x["platform_name"],
            gp_pct=float(x["gp_pct"]),
            gp_vat_pct=float(x["gp_vat_pct"]),
            settlement_cycle_days=int(x["settlement_cycle_days"]),
            settlement_lag_days=int(x["settlement_lag_days"]),
            promo_platform_funded_pct=float(x["promo_platform_funded_pct"]),
            share_of_delivery=float(x["share_of_delivery"]),
        )
        for x in d["platforms"]
    ]
    total_share = sum(p.share_of_delivery for p in platforms)
    assert abs(total_share - 1.0) < 1e-6, f"share_of_delivery must sum to 1, got {total_share}"

    return Catalog(
        branches=branches,
        franchisees=b.get("franchisees", []),
        products=products,
        promotions=promotions,
        franchise_terms=terms,
        platforms=platforms,
        settlement_noise=d["settlement_noise"],
        vat_rate=float(f["vat_rate"]),
        hq_supply_markup_pct=float(f["hq_supply_markup_pct"]),
        sim=s,
    )
