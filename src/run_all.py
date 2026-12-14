#!/usr/bin/env python3
"""Rebuild the whole P48 pack and run every check, in order.

Default rebuilds the SAMPLE data from seed 48 first — that
OVERWRITES data/raw/*.csv, so never run the default on real client
data. For client aggregates already in data/raw, use
`python3 src/run_all.py --skip-generate`.

Run: python3 src/run_all.py [--skip-generate]
"""
import subprocess
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
STEPS = ["generate_data.py", "build_db.py", "analysis.py",
         "build_charts.py", "build_workbook.py", "recalc.py",
         "build_report.py", "checks.py"]


def main():
    steps = STEPS[1:] if "--skip-generate" in sys.argv[1:] else STEPS
    for step in steps:
        print(f"== src/{step}")
        r = subprocess.run([sys.executable, str(ROOT / "src" / step)],
                           cwd=ROOT)
        if r.returncode != 0:
            print(f"FAIL: src/{step} exited {r.returncode}", file=sys.stderr)
            raise SystemExit(r.returncode)
    print("P48 rebuild complete - all checks passed.")


if __name__ == "__main__":
    main()
