#!/usr/bin/env python3
"""Rebuild the whole P48 pack and run every check, in order.

Run: python3 src/run_all.py
"""
import subprocess
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
STEPS = ["generate_data.py", "build_db.py", "analysis.py",
         "build_charts.py", "build_workbook.py", "recalc.py",
         "build_report.py", "checks.py"]


def main():
    for step in STEPS:
        print(f"== src/{step}")
        r = subprocess.run([sys.executable, str(ROOT / "src" / step)],
                           cwd=ROOT)
        if r.returncode != 0:
            print(f"FAIL: src/{step} exited {r.returncode}", file=sys.stderr)
            raise SystemExit(r.returncode)
    print("P48 rebuild complete - all checks passed.")


if __name__ == "__main__":
    main()
