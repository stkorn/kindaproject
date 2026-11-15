# Learning progress

> Claude อัปเดตไฟล์นี้ตอนจบทุก session · ผู้ใช้แก้/เติมได้เสมอ

## สถานะปัจจุบัน
- **Milestone**: M2 — dbt (staging เสร็จ, ต่อด้วย source `reference` แล้วไป marts) · M1 ✅ merged (PR #2, `98426e1`) · M0 ✅ merged (PR #1, `44ad4c5`)
- **Branch**: `m2-dbt`
- **ก้าวถัดไป**: commit source `reference` ใน `_source.yml` (ยังไม่ commit) → staging ของ reference + tests ตาม ADR-007 → ตอบคำถาม `cost` รวม VAT ไหม → `fct_orders` ตาม ADR-006

## Log
### 2026-11-01 — เริ่มใหม่จากศูนย์
- ย้ายงานเดิมไปเป็น reference worktree (`../kinda-data-platform-reference`, branch `reference`)
- `main` เริ่มด้วย CLAUDE.md, README, .gitignore, ไฟล์นี้

### 2026-11-01/02 — M0 Repo foundation
- ADR-001: root `pyproject.toml` เดียว (ทางเลือก B), producer อยู่ใน `generator/`, Spark tests ใน `streaming/tests/` รันใน container
- Poetry: `poetry.toml` (in-project venv), `requires-python = ">=3.14,<3.15"`, `package-mode = false`, dev group = pytest, ruff, pre-commit
- เช็ค wheel cp314 macOS arm64: duckdb (abi3), dbt-core/dbt-duckdb (pure), msgpack, protobuf ผ่านหมด → อยู่ 3.14 ได้
- `.gitignore` จัดหมวด: secrets (`.env.*`, `*key*/*credential*/*service-account*.json`), caches, DuckDB, dbt, Spark local
- Makefile: `install` (check --lock → sync → pre-commit install), `lint`, `test`
- pre-commit: pre-commit-hooks v6.0.0 (detect-private-key, large files, yaml/toml, EOF, whitespace, merge conflict) + ruff แบบ `repo: local`
- ruff: config ใน `pyproject.toml`, `extend-select = ["DTZ", "I"]`
- DoD: clone สะอาด → `make install` exit 0, `pip freeze` เหมือน env เดิมทุกตัว (Claude รันตรวจให้ ผู้ใช้เลือกข้ามการรันเอง)

### 2026-11-03/04 — M1 Config + generator
- ADR-003 schema bronze (ผู้ใช้ออกแบบคอลัมน์เอง ผ่านการคุยหลายรอบ: grain 2 ตาราง, `platform_order_ref`, `status`, ยอดเต็มแม้ยกเลิก)
- ADR-004 pydantic + `simulation.yaml` + seed ต่อ (branch, date) + Poisson · ADR-005 ผังไฟล์ Hive partition รายวัน
- `generator/`: `config.py`, `demand.py`, `orders.py`, `bronze.py`, `__main__.py` · `make generate`
- ผล 12 เดือน: 417,013 บิล, 792,863 รายการ, 730 ไฟล์, 16 MB, ใช้เวลา ~7 วินาที · byte-identical ข้าม process
- ตรวจจากไฟล์จริง: PK ไม่ซ้ำ, ไม่มี orphan, ยอดบิลตรงกับผลรวม items ทุกใบ, ไม่มีบิลในวันปิด
- DoD เพิ่มสาขา: ลองเพิ่ม BKK03 ใน config อย่างเดียว ได้บิลของสาขาใหม่ และสาขาเดิมไม่เปลี่ยน
- **Claude เขียนให้ตามที่ผู้ใช้ขอ**: `config.py` (แก้จากร่างของผู้ใช้), tests ทั้งหมด, `demand.py`, `orders.py`, `bronze.py`, CLI และตัวเลขใน `simulation.yaml`
- ตั้ง VS Code ให้รัน pytest ผ่าน Testing tab (Python Environments extension ไม่สน `python.defaultInterpreterPath`)
- ADR-006 นิยามรายได้/VAT/GP: ปัดเศษรายบิล, สูตรทั้งหมดอยู่ที่ `fct_orders` ที่เดียว, `revenue_thb` นับเฉพาะ `completed`
- merge เข้า `main` (PR #2)

### 2026-11-07/08 — M2 dbt (staging) + reference data
- dbt project + profile DuckDB, source `bronze` อ่าน Parquet ผ่าน `external_location` (hive partitioning)
- `stg_orders`, `stg_order_items` ระบุคอลัมน์ชัด (ไม่ `select *`)
- generic tests ตาม ADR-003 ใน `_stg_models.yml` + singular tests: PK `(order_id, line_no)` ไม่ซ้ำ,
  ยอดบิลเท่ากับผลรวม items, `walk_in` ไม่มี `platform_order_ref`
- ADR-007: generator export `config/business.yaml` เป็น `data/reference/<entity>.parquet` (6 ตาราง) ตอน `make generate`
  → `generator/reference.py` + `tests/test_reference.py`
- เพิ่ม source `reference` ใน `_source.yml` แล้ว **ยังไม่ commit** (ไฟล์ไม่มี newline ท้ายไฟล์ pre-commit จะแก้ให้)

## สิ่งที่เข้าใจแล้ว
- แยกโฟลเดอร์ตาม data flow / deployable unit (ก่อน Kafka = generator, หลัง Kafka = streaming)
- `poetry.toml` (commit ได้) vs `poetry config` global (อยู่แค่เครื่องเดียว)
- ทำไม commit `poetry.lock`: pin เวอร์ชันจริง + transitive deps + hash, `content-hash` ผูกกับ pyproject (ขอเฉลย — ควรทบทวน)
- `[project]` คือ metadata มาตรฐาน, config เครื่องมือทุกตัวอยู่ใต้ `[tool.*]`
- pytest collection error หยุดทั้งรอบ (exit 2), ไม่มี test = exit 5
- gitignore แบบ fail-safe vs fail-open, defense in depth (ชื่อไฟล์ / เนื้อหา / ไม่มี key เลยด้วย ADC)

- Grain และ functional dependency, bronze ไม่กรองไม่คำนวณ, repeating group anti-pattern

## สิ่งที่ยังสับสน / อยากทบทวน
- `Decimal` × `float` ไม่แปลงให้อัตโนมัติ (`TypeError`) · pydantic แปลง float เป็น Decimal ผ่าน `str()`
- ทำไม seed เดียวแบบ sequential ทำให้ข้อมูลขึ้นกับลำดับสาขา
- คำถามที่ยังไม่ได้ตอบ: ผลของ VAT ตอน reconcile เงินจาก Grab · เพิ่มเมนูแล้วไม่ใส่ weight เกิดอะไร · golden test ต่างจาก test ใน process เดียวอย่างไร
- `poetry install` vs `poetry sync` (ตอนแรกเข้าใจว่า install ลบของเกิน)
- `.PHONY` และ target ที่เป็นไฟล์จริง (`test: install` trade-off — ขอเฉลย)
- pre-commit hook id มาจาก `.pre-commit-hooks.yaml` ของแต่ละ repo
- `select` vs `extend-select` / `exclude` vs `extend-exclude`

## ค้างไว้ทำทีหลัง
- **ค้างจาก M1**: review ข้อที่ผู้ใช้เลือกไม่แก้ตอนนี้: ตรวจ `ref_prefix` กับ channel ที่ config, golden test, docstring ของ `orders.py` บรรทัด 5 (บอกผิดว่าแก้โค้ดแล้ววันอื่นไม่กระทบ), helper `pick()`, `status` เป็น `Literal`, error เมื่อไม่ส่ง context
- **M2**: ตัดสินใจว่า `cost` ใน config รวม VAT หรือไม่ แล้วตั้งชื่อคอลัมน์ให้บอกชัด (คำถามเปิดใน ADR-007) ก่อนทำ P&L
- **M2**: นิยาม royalty และ COGS ยังไม่มีใน ADR-006 → ADR ใหม่ตอนทำ mart นั้น
- **M2**: test "บิลทุกใบมาจากช่องทางที่สาขาเปิด" ผ่าน `branch_channels` และเปลี่ยน `accepted_values` ของ `channel_id` เป็น `relationships` (ADR-007)
- **M2**: README ยังไม่มี `make generate` ในตารางคำสั่ง
- **M4**: Spark checkpoint ให้อยู่ใต้ `data/` (ถูก ignore อยู่แล้ว)
- **M8**: ใช้ `gcloud auth application-default login` แทนไฟล์ service-account key
- **M9**: `make lint` ควรมี `ruff format --check` ด้วย (ตอนนี้ format ตรวจแค่ใน pre-commit); CI รัน pre-commit ซ้ำเพราะ `--no-verify` ข้ามได้
