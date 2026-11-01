"""CLI: จำลอง POS ของทั้ง 5 สาขายิง event แบบ real-time เข้า Kafka

Topics (ดู docs/02-data-model.md):
    pos.orders.v1          key=order_id   value=order header + items (nested)   1 msg ต่อบิล
    pos.order_status.v1    key=order_id   value=status transition                หลาย msg ต่อบิล

ตัวอย่าง:
    python -m kinda_sim.producer --speed 60                 # 1 นาทีจริง = 1 ชั่วโมงร้าน (เร่ง 60 เท่า)
    python -m kinda_sim.producer --speed 1 --date 2026-11-01
    python -m kinda_sim.producer --dry-run                  # พิมพ์ลง stdout ไม่ต่อ Kafka

แนวคิดสำคัญที่ฝึกจากไฟล์นี้:
    - key = order_id  → ทุก event ของบิลเดียวกันไปอยู่ partition เดียว → ลำดับถูกต้อง (ordering guarantee)
    - ส่ง header + items ใน message เดียว → consumer ไม่ต้อง join ข้าม topic ตอน stream
    - มี producer_ts เพื่อวัด end-to-end latency ที่ Spark
    - --late-rate จำลอง event มาช้า (late-arriving) เพื่อฝึก watermark ใน Spark
"""
from __future__ import annotations

import argparse
import json
import os
import random
import sys
import time
from datetime import date, datetime, timedelta

from .catalog import load_catalog
from .orders import generate_day

TOPIC_ORDERS = os.environ.get("KAFKA_TOPIC_ORDERS", "pos.orders.v1")
TOPIC_STATUS = os.environ.get("KAFKA_TOPIC_STATUS", "pos.order_status.v1")


def _make_producer(bootstrap: str):
    from confluent_kafka import Producer  # type: ignore

    return Producer({
        "bootstrap.servers": bootstrap,
        "acks": "all",                    # รอให้ทุก replica รับ → ไม่หายแม้ broker ตาย
        "enable.idempotence": True,       # กันส่งซ้ำตอน retry
        "linger.ms": 20,
        "compression.type": "lz4",
    })


def build_timeline(d: date, seed: int, late_rate: float):
    """รวม event ของทุกสาขาในวันนั้น เรียงตามเวลา → [(ts, topic, key, payload)]"""
    cat = load_catalog()
    rng = random.Random(seed)
    timeline = []
    for branch in cat.branches:
        brng = random.Random(f"{seed}:{branch.branch_id}:{d.isoformat()}")
        batch = generate_day(cat, branch, d, brng)
        items_by_order: dict[str, list] = {}
        for it in batch.order_items:
            items_by_order.setdefault(it["order_id"], []).append(it)
        for o in batch.orders:
            payload = dict(o)
            payload["items"] = items_by_order.get(o["order_id"], [])
            timeline.append((datetime.fromisoformat(o["order_ts"]), TOPIC_ORDERS, o["order_id"], payload))
        for e in batch.status_events:
            ts = datetime.fromisoformat(e["event_ts"])
            if rng.random() < late_rate:                         # จำลอง event ที่เดินทางมาช้า
                ts = ts + timedelta(minutes=rng.randint(3, 20))
                e = dict(e, late_arrival=True)
            timeline.append((ts, TOPIC_STATUS, e["order_id"], e))
    timeline.sort(key=lambda x: x[0])
    return timeline


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--bootstrap", default=os.environ.get("KAFKA_BOOTSTRAP", "localhost:9092"))
    ap.add_argument("--date", default=date.today().isoformat(), help="วันที่ร้านที่จะจำลอง")
    ap.add_argument("--speed", type=float, default=60.0, help="ตัวเร่งเวลา (60 = 1 นาทีจริงเท่ากับ 1 ชั่วโมงร้าน)")
    ap.add_argument("--seed", type=int, default=int(time.time()))
    ap.add_argument("--late-rate", type=float, default=0.02)
    ap.add_argument("--from-hour", type=int, default=None, help="เริ่มเล่นจากชั่วโมงนี้ (ข้ามช่วงเช้า)")
    ap.add_argument("--dry-run", action="store_true")
    a = ap.parse_args()

    d = date.fromisoformat(a.date)
    timeline = build_timeline(d, a.seed, a.late_rate)
    if a.from_hour is not None:
        timeline = [t for t in timeline if t[0].hour >= a.from_hour]
    if not timeline:
        print("no events for that day", file=sys.stderr)
        return

    producer = None if a.dry_run else _make_producer(a.bootstrap)
    print(f"replaying {len(timeline):,} events for {d} at {a.speed}x → {a.bootstrap if producer else 'stdout'}")

    sim_start = timeline[0][0]
    wall_start = time.time()
    sent = 0

    def on_delivery(err, msg):
        if err is not None:
            print(f"delivery failed: {err}", file=sys.stderr)

    for ts, topic, key, payload in timeline:
        target_wall = wall_start + (ts - sim_start).total_seconds() / a.speed
        delay = target_wall - time.time()
        if delay > 0:
            time.sleep(delay)
        payload = dict(payload, producer_ts=datetime.now().isoformat(timespec="milliseconds"))
        body = json.dumps(payload, ensure_ascii=False, default=str)
        if producer is None:
            print(f"[{topic}] {key} {body[:160]}")
        else:
            producer.produce(topic, key=key.encode(), value=body.encode("utf-8"), callback=on_delivery)
            producer.poll(0)
        sent += 1
        if sent % 200 == 0:
            print(f"  sent {sent:,}/{len(timeline):,}  sim-time={ts:%H:%M}")

    if producer is not None:
        producer.flush(30)
    print(f"finished: {sent:,} events")


if __name__ == "__main__":
    main()
