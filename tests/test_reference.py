"""Test ของ reference data (ADR-007): business.yaml ออกมาเป็น 6 ไฟล์ที่ dbt อ่านและ join ได้

ทดสอบผ่านไฟล์ที่เขียนจริง เพราะไฟล์คือสัญญากับ dbt source `reference`
ฟังก์ชันช่วยข้างใน (channel_rows ฯลฯ) จะเปลี่ยนชื่อหรือรูปแบบได้โดยไม่ทำให้ test พัง
"""

from decimal import Decimal

import pyarrow as pa
import pyarrow.parquet as pq
import pytest

from generator.__main__ import main
from generator.config import Channel, Weekly, load_config
from generator.reference import write_reference

CFG = load_config("config/business.yaml")

# ADR-007: ชื่อไฟล์ และคอลัมน์ตามลำดับ
COLUMNS = {
    "franchisees": ["franchisee_id", "franchisee_name", "royalty_rate"],
    "cities": ["city_id", "city_name", "region"],
    "branches": ["branch_id", "branch_name", "city_id", "franchisee_id"],
    "branch_channels": ["branch_id", "channel_id"],
    "channels": [
        "channel_id",
        "channel_name",
        "gp_rate",
        "settlement_type",
        "settlement_days",
        "settlement_weekday",
    ],
    "menu": ["menu_id", "menu_name", "price_incl_vat_thb", "cost_thb"],
}
RATE = pa.decimal128(5, 4)
MONEY = pa.decimal128(10, 2)


@pytest.fixture
def ref_dir(tmp_path):
    # โฟลเดอร์ยังไม่มี: write_reference ต้องสร้างเอง
    out = tmp_path / "reference"
    write_reference(CFG, out)
    return out


def read(ref_dir, entity: str) -> pa.Table:
    return pq.read_table(ref_dir / f"{entity}.parquet")


def rows_by(table: pa.Table, key: str) -> dict:
    return {r[key]: r for r in table.to_pylist()}


# ---------- ไฟล์และคอลัมน์ ----------


def test_writes_one_file_per_entity(ref_dir):
    assert sorted(p.name for p in ref_dir.iterdir()) == sorted(
        f"{e}.parquet" for e in COLUMNS
    )


@pytest.mark.parametrize("entity", COLUMNS)
def test_columns_match_adr_007(ref_dir, entity):
    assert read(ref_dir, entity).column_names == COLUMNS[entity]


@pytest.mark.parametrize(
    ("entity", "expected"),
    [
        ("franchisees", len(CFG.franchisees)),
        ("cities", len(CFG.cities)),
        ("branches", len(CFG.branches)),
        ("channels", len(CFG.channels)),
        ("menu", len(CFG.menu)),
        # bridge: หนึ่งแถวต่อคู่ (สาขา, ช่องทาง)
        ("branch_channels", sum(len(b.channels) for b in CFG.branches)),
    ],
)
def test_one_row_per_config_entry(ref_dir, entity, expected):
    assert read(ref_dir, entity).num_rows == expected


# ---------- ชนิดข้อมูล ----------


@pytest.mark.parametrize("entity", COLUMNS)
def test_ids_are_strings(ref_dir, entity):
    # id เป็น string เหมือนใน bronze จึง join กันได้โดยไม่ต้อง cast
    schema = read(ref_dir, entity).schema
    for name in schema.names:
        if name.endswith("_id"):
            assert schema.field(name).type == pa.string(), name


@pytest.mark.parametrize(
    ("entity", "column", "dtype"),
    [
        ("franchisees", "royalty_rate", RATE),
        ("channels", "gp_rate", RATE),
        ("menu", "price_incl_vat_thb", MONEY),
        ("menu", "cost_thb", MONEY),
        ("channels", "settlement_days", pa.int32()),
        # ใช้ "mon".."sun" เหมือนใน config แทนตัวเลข เพราะแต่ละระบบนับวันในสัปดาห์ไม่เหมือนกัน
        ("channels", "settlement_weekday", pa.string()),
    ],
)
def test_column_types(ref_dir, entity, column, dtype):
    assert read(ref_dir, entity).schema.field(column).type == dtype


def test_rate_reads_back_as_exact_decimal(ref_dir):
    gp_rate = rows_by(read(ref_dir, "channels"), "channel_id")["grab"]["gp_rate"]
    assert isinstance(gp_rate, Decimal)
    assert gp_rate == Decimal("0.30")
    assert gp_rate.as_tuple().exponent == -4


# ---------- ค่าต้องตรงกับ config ----------


def test_money_and_rates_match_config(ref_dir):
    menu = rows_by(read(ref_dir, "menu"), "menu_id")
    for m in CFG.menu:
        assert menu[m.menu_id]["price_incl_vat_thb"] == m.price_incl_vat
        assert menu[m.menu_id]["cost_thb"] == m.cost

    franchisees = rows_by(read(ref_dir, "franchisees"), "franchisee_id")
    for f in CFG.franchisees:
        assert franchisees[f.franchisee_id]["royalty_rate"] == f.royalty_rate


def test_branches_keep_their_foreign_keys(ref_dir):
    branches = rows_by(read(ref_dir, "branches"), "branch_id")
    for b in CFG.branches:
        assert branches[b.branch_id]["city_id"] == b.city_id
        assert branches[b.branch_id]["franchisee_id"] == b.franchisee_id


def test_branch_channels_lists_each_pair_once(ref_dir):
    pairs = [
        (r["branch_id"], r["channel_id"])
        for r in read(ref_dir, "branch_channels").to_pylist()
    ]
    assert len(pairs) == len(set(pairs))
    assert [c for b, c in pairs if b == "CPN01"] == ["walk_in", "grab"]


# ---------- settlement: object เดียวแบนเป็น 3 คอลัมน์ ----------


def test_days_after_fills_days_only(ref_dir):
    channels = rows_by(read(ref_dir, "channels"), "channel_id")
    assert channels["grab"]["settlement_type"] == "days_after"
    assert channels["grab"]["settlement_days"] == 1
    assert channels["grab"]["settlement_weekday"] is None
    # walk_in ได้เงินทันทีคือ 0 วัน ซึ่งต่างจาก null
    assert channels["walk_in"]["settlement_days"] == 0


def test_weekly_fills_weekday_only(tmp_path):
    # config จริงยังไม่มีช่องทาง weekly จึงเพิ่มช่องทางสมมติเพื่อทดสอบอีกแบบ
    weekly = Channel(
        channel_id="robinhood",
        channel_name="Robinhood",
        gp_rate=Decimal("0.25"),
        settlement=Weekly(type="weekly", weekday="fri"),
    )
    cfg = CFG.model_copy(update={"channels": [*CFG.channels, weekly]})
    write_reference(cfg, tmp_path)

    row = rows_by(read(tmp_path, "channels"), "channel_id")["robinhood"]
    assert row["settlement_type"] == "weekly"
    assert row["settlement_weekday"] == "fri"
    assert row["settlement_days"] is None


# ---------- CLI และการเขียนซ้ำ ----------


def test_cli_writes_reference_next_to_bronze(tmp_path):
    # make generate คำสั่งเดียวได้ data/ ครบ: <out>/reference และ <out>/bronze
    main(["--start", "2026-11-03", "--end", "2026-11-03", "--out", str(tmp_path)])
    assert sorted(p.name for p in (tmp_path / "reference").iterdir()) == sorted(
        f"{e}.parquet" for e in COLUMNS
    )
    assert (tmp_path / "bronze" / "orders").is_dir()


def test_rewrite_gives_identical_files(ref_dir):
    # ADR-007: เขียนทับทั้งไฟล์ ถ้า config ไม่เปลี่ยน ผลต้องเหมือนเดิม และไม่มีไฟล์ชั่วคราวค้าง
    before = {p.name: p.read_bytes() for p in ref_dir.iterdir()}
    write_reference(CFG, ref_dir)
    assert {p.name: p.read_bytes() for p in ref_dir.iterdir()} == before
