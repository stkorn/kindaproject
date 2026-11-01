# Airflow image ของโปรเจค: Airflow 3.3 + Java (สำหรับ spark-submit local mode) + dbt + duckdb + GCP libs
FROM apache/airflow:3.3.2-python3.11

USER root
RUN apt-get update \
 && apt-get install -y --no-install-recommends openjdk-17-jre-headless procps curl \
 && apt-get clean && rm -rf /var/lib/apt/lists/*
ENV JAVA_HOME=/usr/lib/jvm/java-17-openjdk-amd64
# บน Apple Silicon (arm64) path จะเป็น java-17-openjdk-arm64 — ให้ symlink ครอบไว้
RUN [ -d /usr/lib/jvm/java-17-openjdk-arm64 ] && ln -s /usr/lib/jvm/java-17-openjdk-arm64 /usr/lib/jvm/java-17-openjdk-amd64 || true

USER airflow
COPY requirements.txt /tmp/requirements.txt
# constraint ของ Airflow ป้องกัน dependency ชนกัน (เป็นวิธีที่ Airflow แนะนำ)
RUN pip install --no-cache-dir -r /tmp/requirements.txt \
    --constraint "https://raw.githubusercontent.com/apache/airflow/constraints-3.3.2/constraints-3.11.txt" \
 || pip install --no-cache-dir -r /tmp/requirements.txt
