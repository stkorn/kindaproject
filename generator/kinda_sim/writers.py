"""เขียนข้อมูลลง data lake (local filesystem หรือ GCS) ใน layout แบบ Hive partition

  <LAKE_ROOT>/bronze/<table>/dt=YYYY-MM-DD/part-<n>.parquet

LAKE_ROOT อ่านจาก env KINDA_LAKE_ROOT  เช่น  ./data/lake  หรือ  gs://kinda-lake-dev
pyarrow รองรับ gs:// ผ่าน fsspec/gcsfs ถ้าติดตั้ง (pip install gcsfs)
"""
from __future__ import annotations

import os
from collections.abc import Iterable
from pathlib import Path
from typing import Any

import pyarrow as pa
import pyarrow.parquet as pq
from pyarrow import fs as pafs

DEFAULT_LAKE = Path(__file__).resolve().parents[2] / "data" / "lake"


def lake_root() -> str:
    return os.environ.get("KINDA_LAKE_ROOT", str(DEFAULT_LAKE))


def _filesystem(root: str):
    if root.startswith("gs://"):
        import gcsfs  # type: ignore

        return pafs.PyFileSystem(pafs.FSSpecHandler(gcsfs.GCSFileSystem())), root[len("gs://"):]
    return pafs.LocalFileSystem(), root


def write_partition(table_name: str, dt: str, rows: Iterable[dict[str, Any]], part: int = 0, layer: str = "bronze") -> str | None:
    rows = list(rows)
    if not rows:
        return None
    root = lake_root()
    fs, base = _filesystem(root)
    dir_path = f"{base}/{layer}/{table_name}/dt={dt}"
    fs.create_dir(dir_path, recursive=True)
    path = f"{dir_path}/part-{part:04d}.parquet"
    table = pa.Table.from_pylist(rows)
    with fs.open_output_stream(path) as sink:
        pq.write_table(table, sink, compression="snappy")
    return path


def write_table(table_name: str, rows: Iterable[dict[str, Any]], layer: str = "reference") -> str | None:
    """ตารางที่ไม่ partition (เช่น master data snapshot)"""
    rows = list(rows)
    if not rows:
        return None
    root = lake_root()
    fs, base = _filesystem(root)
    dir_path = f"{base}/{layer}/{table_name}"
    fs.create_dir(dir_path, recursive=True)
    path = f"{dir_path}/part-0000.parquet"
    with fs.open_output_stream(path) as sink:
        pq.write_table(pa.Table.from_pylist(rows), sink, compression="snappy")
    return path
