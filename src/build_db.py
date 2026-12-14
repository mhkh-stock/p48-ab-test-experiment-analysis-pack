#!/usr/bin/env python3
"""Load the SAMPLE CSVs into SQLite (data/processed/experiments.db).

The .db is a local build artefact, rebuildable from the pushed CSVs
and schema; it is not stored in the repo (see .gitignore).

Run: python3 src/build_db.py
"""
import csv
import sqlite3
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
RAW, DB = ROOT / "data" / "raw", ROOT / "data" / "processed" / "experiments.db"


def load(conn, table, filename):
    with open(RAW / filename, newline="", encoding="utf-8") as fh:
        rows = list(csv.DictReader(fh))
    cols = list(rows[0].keys())
    sql = (f"INSERT INTO {table} ({','.join(cols)}) "
           f"VALUES ({','.join('?' * len(cols))})")
    conn.executemany(sql, [[r[c] for c in cols] for r in rows])
    return len(rows)


def main():
    DB.parent.mkdir(parents=True, exist_ok=True)
    if DB.exists():
        DB.unlink()
    conn = sqlite3.connect(DB)
    try:
        conn.executescript((ROOT / "data" / "schema.sql").read_text("utf-8"))
        n1 = load(conn, "daily_segments", "daily_segments_SAMPLE.csv")
        n2 = load(conn, "other_experiments", "other_experiments_SAMPLE.csv")
        conn.commit()
        total = conn.execute(
            "SELECT SUM(assigned) FROM v_arm_totals").fetchone()[0]
        print(f"loaded {n1} daily segment rows + {n2} other-experiment "
              f"rows; EXP-01 assigned visitors = {total:,}")
    except Exception as exc:  # fail cleanly, no half-built db kept
        conn.close()
        DB.unlink(missing_ok=True)
        print(f"build_db failed: {exc}", file=sys.stderr)
        sys.exit(1)
    conn.close()


if __name__ == "__main__":
    main()
