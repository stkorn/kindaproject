# Kinda Data Platform — คำสั่งที่ใช้บ่อย   (`make help` เพื่อดูทั้งหมด)
SHELL := /bin/bash
ROOT  := $(shell pwd)
export KINDA_LAKE_ROOT   ?= $(ROOT)/data/lake
export KINDA_DUCKDB_PATH ?= $(ROOT)/data/kinda.duckdb
export DBT_PROFILES_DIR  := $(ROOT)/dbt/kinda_finance
export DBT_TARGET        ?= dev_duckdb
# รันทุกคำสั่ง Python ผ่าน Poetry env ของ root (-P = ใช้ pyproject ที่ root แต่ไม่เปลี่ยน cwd)
# → ไม่ต้อง `source .venv/bin/activate` และไม่ติด generator/pyproject.toml ตอน cd เข้าไป
RUN := poetry -P $(ROOT) run

.DEFAULT_GOAL := help
help: ## แสดงคำสั่งทั้งหมด
	@grep -E '^[a-zA-Z_-]+:.*?## .*$$' $(MAKEFILE_LIST) | awk 'BEGIN {FS = ":.*?## "}; {printf "  \033[36m%-22s\033[0m %s\n", $$1, $$2}'

# ---------------------------------------------------------------- Python / data
install: ## ติดตั้ง Python env ด้วย Poetry (main + dbt + dev) ตาม poetry.lock
	poetry sync

install-all: ## ติดตั้งครบทุก group (+ bigquery, kafka)
	poetry sync --with bigquery,kafka

venv: install ## (ชื่อเดิม) = make install

lock: ## อัปเดต poetry.lock หลังแก้ pyproject.toml  (commit ทั้งสองไฟล์)
	poetry lock

seeds: ## สร้าง dbt seeds (CSV) จาก config/*.yaml
	$(RUN) python scripts/build_seeds.py

backfill: ## สร้างข้อมูลย้อนหลัง 12 เดือนลง data/lake/bronze (≈30 วินาที)
	cd generator && $(RUN) python -m kinda_sim.backfill

backfill-small: ## ข้อมูลทดสอบ 1 เดือนล่าสุด (เร็ว)
	cd generator && $(RUN) python -m kinda_sim.backfill --start 2026-10-01 --end 2026-10-31

producer: ## ยิง event real-time เข้า Kafka บน localhost:9092 (รันนอก docker)
	cd generator && $(RUN) python -m kinda_sim.producer --bootstrap localhost:9092 --speed $${SIM_SPEED:-60}

producer-dry: ## ดู event ที่ producer จะส่ง โดยไม่ต่อ Kafka
	cd generator && $(RUN) python -m kinda_sim.producer --dry-run --speed 600 --from-hour 8 | head -40

test-gen: ## รัน unit tests ของ generator
	$(RUN) pytest -q

# ---------------------------------------------------------------- dbt
dbt-deps: ## ติดตั้ง dbt packages
	cd dbt/kinda_finance && $(RUN) dbt deps

dbt-build: ## seed + run + test ทั้งหมด (target จาก DBT_TARGET, ค่าเริ่มต้น dev_duckdb)
	cd dbt/kinda_finance && $(RUN) dbt build --target $(DBT_TARGET)

dbt-run: ## รันโมเดลอย่างเดียว
	cd dbt/kinda_finance && $(RUN) dbt run --target $(DBT_TARGET)

dbt-test: ## ทดสอบอย่างเดียว
	cd dbt/kinda_finance && $(RUN) dbt test --target $(DBT_TARGET)

dbt-docs: ## สร้างและเปิด dbt docs (lineage graph)
	cd dbt/kinda_finance && $(RUN) dbt docs generate --target $(DBT_TARGET) && $(RUN) dbt docs serve --port 8085

query: ## SQL shell บน warehouse local (ใช้ duckdb ตัวเดียวกับ dbt)  เช่น make query SQL="select * from main_marts.fct_hq_pnl_monthly"
	$(RUN) python scripts/query.py $(if $(SQL),"$(SQL)")

# ---------------------------------------------------------------- Docker stack
up: ## เปิด stack ทั้งหมด (Kafka, Spark, Airflow)
	mkdir -p airflow/logs secrets data/lake && docker compose up -d --build

up-sim: ## เปิด stack + POS simulator
	mkdir -p airflow/logs secrets data/lake && docker compose --profile sim up -d --build

down: ## ปิด stack (เก็บข้อมูลไว้)
	docker compose --profile sim down

nuke: ## ปิด stack และลบ volume ทั้งหมด (Kafka offsets, Airflow DB)
	docker compose --profile sim down -v

logs: ## ดู log ทุก service
	docker compose logs -f --tail=100

stream-bronze: ## รัน Spark streaming job: Kafka → bronze parquet (ค้างไว้ใน terminal)
	docker compose exec spark-master spark-submit --master spark://spark-master:7077 \
	  --packages org.apache.spark:spark-sql-kafka-0-10_2.12:3.5.1 \
	  --conf spark.executor.memory=1g --conf spark.driver.memory=1g \
	  /opt/kinda/spark/jobs/stream_bronze.py

stream-hot: ## รัน Spark hot metrics (console sink)
	docker compose exec -e HOT_SINK=console spark-master spark-submit --master spark://spark-master:7077 \
	  --packages org.apache.spark:spark-sql-kafka-0-10_2.12:3.5.1 \
	  --conf spark.executor.memory=1g --conf spark.driver.memory=1g \
	  /opt/kinda/spark/jobs/stream_hot_metrics.py

kafka-tail: ## ดู message ล่าสุดใน topic pos.orders.v1
	docker compose exec kafka /opt/kafka/bin/kafka-console-consumer.sh --bootstrap-server kafka:29092 \
	  --topic pos.orders.v1 --from-beginning --max-messages 5 --property print.key=true

airflow-trigger-daily: ## สั่งรัน DAG รายวันสำหรับเมื่อวาน
	docker compose exec airflow-scheduler airflow dags trigger kinda_daily_finance \
	  --logical-date "$$(date -v-1d +%Y-%m-%dT01:30:00+07:00 2>/dev/null || date -d yesterday +%Y-%m-%dT01:30:00+07:00)"

ui: ## แสดง URL ของทุก UI
	@echo "Kafka UI       http://localhost:8080"
	@echo "Spark master   http://localhost:8081   (app UI http://localhost:4040 ขณะ job รัน)"
	@echo "Airflow 3      http://localhost:8082   (dev: ไม่ต้อง login)"
	@echo "dbt docs       make dbt-docs → http://localhost:8085"

# ---------------------------------------------------------------- Quality
lint: ## ruff + sqlfluff (ถ้าติดตั้ง)
	$(RUN) ruff check generator spark airflow scripts || true
	cd dbt/kinda_finance && ($(RUN) sqlfluff lint models --dialect duckdb || true)

clean-venv: ## ลบ .venv แล้วสร้างใหม่จาก poetry.lock (แก้ env เพี้ยน)
	rm -rf .venv && poetry sync

clean: ## ลบ data lake, duckdb, dbt target (เริ่มใหม่หมด)
	rm -rf data/lake/bronze data/lake/_checkpoints data/lake/hot data/kinda.duckdb dbt/kinda_finance/target

# ---------------------------------------------------------------- GCP (ต้องตั้ง GCP_PROJECT ใน .env หรือ env)
gcp-setup: ## สร้าง bucket, BigQuery datasets, service account, budget alert
	./scripts/gcp/01_setup_project.sh

gcp-sync: ## sync bronze → GCS + สร้าง external tables
	./scripts/gcp/02_sync_lake_and_external_tables.sh

gcp-dbt: ## dbt build บน BigQuery (dev_bq)
	cd dbt/kinda_finance && $(RUN) dbt build --target dev_bq

vm-create: ## สร้าง Spot VM และ firewall
	./scripts/gcp/03_deploy_vm.sh

vm-start: ## เปิด VM
	gcloud compute instances start $${KINDA_VM_NAME:-kinda-platform} --zone $${GCP_ZONE:-asia-southeast1-b}

vm-stop: ## ปิด VM (หยุดคิดเงิน compute)
	gcloud compute instances stop $${KINDA_VM_NAME:-kinda-platform} --zone $${GCP_ZONE:-asia-southeast1-b}

vm-ssh: ## SSH เข้า VM
	gcloud compute ssh $${KINDA_VM_NAME:-kinda-platform} --zone $${GCP_ZONE:-asia-southeast1-b}
