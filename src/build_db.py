#!/usr/bin/env python3
"""Load the SAMPLE CSVs into SQLite (data/processed/experiments.db).

Inputs are fully validated first (src/validate.py) and the database
is built in a temporary file, swapped in only on success — a bad
input file can never destroy a good database or leave a half-built
one. The .db is a local build artefact, rebuildable from the pushed
CSVs and schema; it is not stored in the repo (see .gitignore).

Run: python3 src/build_db.py
"""
import csv
import json
import os
import sqlite3
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
from validate import (DAILY_COLUMNS, OTHER_COLUMNS, validate_daily,
                      validate_others)

ROOT = Path(__file__).resolve().parents[1]
RAW, DB = ROOT / "data" / "raw", ROOT / "data" / "processed" / "experiments.db"


def read_csv(filename):
    with open(RAW / filename, newline="", encoding="utf-8") as fh:
        return list(csv.DictReader(fh))


def main():
    try:
        manifest = json.loads((RAW / "data_manifest.json")
                              .read_text("utf-8"))
        daily, dup1 = validate_daily(
            read_csv("daily_segments_SAMPLE.csv"),
            manifest["main_experiment"]["id"])
        others, dup2 = validate_others(
            read_csv("other_experiments_SAMPLE.csv"))
    except (OSError, ValueError, KeyError) as exc:
        print(f"build_db failed: {exc}", file=sys.stderr)
        sys.exit(1)
    DB.parent.mkdir(parents=True, exist_ok=True)
    tmp = DB.with_suffix(".db.tmp")
    tmp.unlink(missing_ok=True)
    conn = sqlite3.connect(tmp)
    try:
        conn.executescript((ROOT / "data" / "schema.sql").read_text("utf-8"))
        conn.executemany(
            f"INSERT INTO daily_segments ({','.join(DAILY_COLUMNS)}) "
            f"VALUES ({','.join('?' * len(DAILY_COLUMNS))})",
            [[r[c] for c in DAILY_COLUMNS] for r in daily])
        conn.executemany(
            f"INSERT INTO other_experiments ({','.join(OTHER_COLUMNS)}) "
            f"VALUES ({','.join('?' * len(OTHER_COLUMNS))})",
            [[r[c] for c in OTHER_COLUMNS] for r in others])
        conn.commit()
        total = conn.execute(
            "SELECT SUM(assigned) FROM v_arm_totals").fetchone()[0]
        conn.close()
        os.replace(tmp, DB)  # swap in only after a clean build
    except Exception as exc:  # fail cleanly, good db preserved
        conn.close()
        tmp.unlink(missing_ok=True)
        print(f"build_db failed: {exc}", file=sys.stderr)
        sys.exit(1)
    absorbed = dup1 + dup2
    note = f" ({absorbed} identical duplicate rows absorbed)" \
        if absorbed else ""
    print(f"loaded {len(daily)} daily segment rows + {len(others)} "
          f"other-experiment rows{note}; EXP-01 assigned visitors = "
          f"{total:,}")


if __name__ == "__main__":
    main()
