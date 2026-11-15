.PHONY: install lint test generate dbt-build

install:
	poetry check --lock
	poetry sync
	poetry run pre-commit install

lint:
	poetry run ruff check .

test:
	poetry run pytest -v

# 12 เดือนตาม CLAUDE.md · เขียนทับ partition เดิมได้เสมอ (idempotent)
generate:
	poetry run python -m generator --start 2025-11-01 --end 2026-10-31

# รันจาก root เสมอ: path ใน profiles.yml และ external_location เป็น relative จาก root
# build ทั้งโปรเจค (models + tests ทุกชั้น) · ต้อง make generate ก่อนถ้ายังไม่มี data/
dbt-build:
	poetry run dbt build --project-dir dbt --profiles-dir dbt
