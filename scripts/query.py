"""SQL shell เล็กๆ ที่ใช้ duckdb (Python) ตัวเดียวกับ dbt — เวอร์ชันจึงตรงกันเสมอ

ทำไมไม่ใช้ DuckDB CLI (`brew install duckdb`)?
  ไฟล์ .duckdb ผูกกับ storage version ของ DuckDB ที่สร้างมัน ถ้า dbt-duckdb (ใน venv) ใหม่กว่า CLI
  จะเจอ "Trying to read a database file with version number …" — ใช้ library ตัวเดียวกันตัดปัญหานี้ทิ้ง

ใช้:
    make query                                   # interactive
    make query SQL="select * from main_marts.fct_hq_pnl_monthly"
คำสั่งพิเศษ: .tables  .schema <table>  .quit   (SQL จบด้วย ; ถ้าพิมพ์หลายบรรทัด)
"""
from __future__ import annotations

import os
import sys

import duckdb

DB = os.environ.get("KINDA_DUCKDB_PATH", "data/kinda.duckdb")


def run(con: duckdb.DuckDBPyConnection, sql: str) -> None:
    try:
        rel = con.sql(sql)
        if rel is not None:
            rel.show(max_rows=50, max_width=200)
    except duckdb.Error as e:
        print(f"error: {e}")


def main() -> None:
    if not os.path.exists(DB):
        sys.exit(f"ไม่พบ {DB} — รัน `make dbt-build` ก่อน")
    con = duckdb.connect(DB, read_only=True)
    print(f"duckdb {duckdb.__version__} · {DB} (read-only) · .tables / .schema <t> / .quit")

    if len(sys.argv) > 1:                     # non-interactive
        run(con, " ".join(sys.argv[1:]))
        return

    try:
        import readline  # noqa: F401  ลูกศรขึ้น/ลง ดูประวัติคำสั่ง
    except ImportError:
        pass

    buf: list[str] = []
    while True:
        try:
            line = input("kinda> " if not buf else "   ...> ")
        except (EOFError, KeyboardInterrupt):
            print()
            break
        cmd = line.strip()
        if not buf and cmd in (".quit", ".exit", "\\q"):
            break
        if not buf and cmd == ".tables":
            run(con, "select table_schema, table_name, table_type from information_schema.tables "
                     "where table_schema like 'main_%' order by 1, 2")
            continue
        if not buf and cmd.startswith(".schema"):
            t = cmd.split(maxsplit=1)[1] if " " in cmd else ""
            run(con, f"describe {t}" if t else "select 'usage: .schema main_marts.fct_orders'")
            continue
        buf.append(line)
        if cmd.endswith(";"):
            run(con, "\n".join(buf))
            buf = []


if __name__ == "__main__":
    main()
