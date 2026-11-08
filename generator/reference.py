"""Export reference data จาก business.yaml เป็น Parquet ให้ dbt อ่าน (ADR-007)

หนึ่ง entity = หนึ่งไฟล์: <root>/<entity>.parquet · เขียนทับทั้งไฟล์ทุกครั้ง
config ผ่านการตรวจใน config.py แล้ว ที่นี่แค่แปลงรูป ไม่ต้องตรวจซ้ำ
"""

from collections.abc import Callable
from pathlib import Path

import pyarrow as pa

from generator.bronze import MONEY, write_table
from generator.config import BusinessConfig, DaysAfter, Weekly

# อัตรา 0.0000–1.0000: ใช้คูณกับเงิน จึงเป็น decimal ไม่ใช่ float
RATE = pa.decimal128(5, 4)

FRANCHISEES_SCHEMA = pa.schema(
    [
        pa.field("franchisee_id", pa.string(), nullable=False),
        pa.field("franchisee_name", pa.string(), nullable=False),
        pa.field("royalty_rate", RATE, nullable=False),
    ]
)

CITIES_SCHEMA = pa.schema(
    [
        pa.field("city_id", pa.string(), nullable=False),
        pa.field("city_name", pa.string(), nullable=False),
        pa.field("region", pa.string(), nullable=False),
    ]
)

BRANCHES_SCHEMA = pa.schema(
    [
        pa.field("branch_id", pa.string(), nullable=False),
        pa.field("branch_name", pa.string(), nullable=False),
        pa.field("city_id", pa.string(), nullable=False),
        pa.field("franchisee_id", pa.string(), nullable=False),
    ]
)

BRANCH_CHANNELS_SCHEMA = pa.schema(
    [
        pa.field("branch_id", pa.string(), nullable=False),
        pa.field("channel_id", pa.string(), nullable=False),
    ]
)

CHANNELS_SCHEMA = pa.schema(
    [
        pa.field("channel_id", pa.string(), nullable=False),
        pa.field("channel_name", pa.string(), nullable=False),
        pa.field("gp_rate", RATE, nullable=False),
        pa.field("settlement_type", pa.string(), nullable=False),
        pa.field("settlement_days", pa.int32()),  # null เมื่อเป็น weekly
        # "mon".."sun" เหมือน config: แต่ละระบบนับเลขวันในสัปดาห์ไม่เหมือนกัน
        pa.field("settlement_weekday", pa.string()),  # null เมื่อเป็น days_after
    ]
)

MENU_SCHEMA = pa.schema(
    [
        pa.field("menu_id", pa.string(), nullable=False),
        pa.field("menu_name", pa.string(), nullable=False),
        pa.field("price_incl_vat_thb", MONEY, nullable=False),
        pa.field("cost_thb", MONEY, nullable=False),
    ]
)


def franchisee_rows(cfg: BusinessConfig) -> list[dict]:
    return [
        {
            "franchisee_id": f.franchisee_id,
            "franchisee_name": f.franchisee_name,
            "royalty_rate": f.royalty_rate,
        }
        for f in cfg.franchisees
    ]


def city_rows(cfg: BusinessConfig) -> list[dict]:
    return [
        {"city_id": c.city_id, "city_name": c.city_name, "region": c.region}
        for c in cfg.cities
    ]


def branch_rows(cfg: BusinessConfig) -> list[dict]:
    return [
        {
            "branch_id": b.branch_id,
            "branch_name": b.branch_name,
            "city_id": b.city_id,
            "franchisee_id": b.franchisee_id,
        }
        for b in cfg.branches
    ]


def branch_channel_rows(cfg: BusinessConfig) -> list[dict]:
    # list ใน config แยกเป็น bridge table: หนึ่งแถวต่อคู่ (สาขา, ช่องทาง)
    return [
        {"branch_id": b.branch_id, "channel_id": channel_id}
        for b in cfg.branches
        for channel_id in b.channels
    ]


def channel_rows(cfg: BusinessConfig) -> list[dict]:
    # settlement object เดียวแบนเป็น 3 คอลัมน์ · คอลัมน์ที่ไม่เกี่ยวกับ type นั้นเป็น null
    rows = []
    for c in cfg.channels:
        s = c.settlement
        rows.append(
            {
                "channel_id": c.channel_id,
                "channel_name": c.channel_name,
                "gp_rate": c.gp_rate,
                "settlement_type": s.type,
                "settlement_days": s.days if isinstance(s, DaysAfter) else None,
                "settlement_weekday": s.weekday if isinstance(s, Weekly) else None,
            }
        )
    return rows


def menu_rows(cfg: BusinessConfig) -> list[dict]:
    return [
        {
            "menu_id": m.menu_id,
            "menu_name": m.menu_name,
            "price_incl_vat_thb": m.price_incl_vat,
            "cost_thb": m.cost,
        }
        for m in cfg.menu
    ]


TABLES: dict[str, tuple[pa.Schema, Callable[[BusinessConfig], list[dict]]]] = {
    "franchisees": (FRANCHISEES_SCHEMA, franchisee_rows),
    "cities": (CITIES_SCHEMA, city_rows),
    "branches": (BRANCHES_SCHEMA, branch_rows),
    "branch_channels": (BRANCH_CHANNELS_SCHEMA, branch_channel_rows),
    "channels": (CHANNELS_SCHEMA, channel_rows),
    "menu": (MENU_SCHEMA, menu_rows),
}


def write_reference(cfg: BusinessConfig, root: Path) -> None:
    for entity, (schema, rows) in TABLES.items():
        write_table(rows(cfg), schema, root / f"{entity}.parquet")
