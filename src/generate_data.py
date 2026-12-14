#!/usr/bin/env python3
"""Generate the SAMPLE experiment data for P48 (seed 48).

Fictional business: Hazara Bazaar Online, Abbottabad — a Pakistani
e-commerce store that does not exist. Three experiments, clearly
separated:

  EXP-01  main test: new one-page checkout vs old three-step checkout,
          35 days (5 full Mon-Sun weeks), 50/50 visitor randomisation.
          Delivered as daily aggregates by arm x device x customer type
          with sufficient statistics (sums and sums of squares) so every
          test in the pack can be recomputed exactly from the CSV.
  EXP-02  broken test: homepage banner, assignment bug (52/48 split).
          Exists to demonstrate the SRM check catching it. Its effect
          must NOT be interpreted.
  EXP-03  underpowered test: free-shipping threshold, stopped early.
          Exists to demonstrate an honest "inconclusive" verdict.

Planted truth (demo only, recorded in the manifest): EXP-01 treatment
lifts conversion most on mobile / new visitors, barely on desktop
returning visitors, with a small novelty bump in week 1. Refund rate
is unchanged, page errors and latency are slightly worse. The analysis
never reads the planted truth; it works from the aggregates only.

Run: python3 src/generate_data.py
Outputs: data/raw/daily_segments_SAMPLE.csv
         data/raw/other_experiments_SAMPLE.csv
         data/raw/data_manifest.json
"""
import csv
import json
from datetime import date, timedelta
from pathlib import Path

import numpy as np

ROOT = Path(__file__).resolve().parents[1]
RAW = ROOT / "data" / "raw"

START = date(2026, 10, 5)          # a Monday
DAYS = 35                          # 5 full weeks, fixed in advance
BASE = {("mobile", "new"): 0.038, ("mobile", "returning"): 0.058,
        ("desktop", "new"): 0.052, ("desktop", "returning"): 0.078}
EFFECT = {("mobile", "new"): 1.20, ("mobile", "returning"): 1.14,
          ("desktop", "new"): 1.06, ("desktop", "returning"): 1.02}
TRAFFIC_WD = [0.92, 0.95, 1.00, 1.03, 1.08, 1.12, 0.98]   # Mon..Sun
CONV_WD = [0.94, 0.97, 1.00, 1.02, 1.05, 1.07, 0.96]


def main():
    rng = np.random.default_rng(48)
    rng_lat = np.random.default_rng(4801)   # separate stream: latency
    RAW.mkdir(parents=True, exist_ok=True)
    rows = []
    for d in range(DAYS):
        day = START + timedelta(days=d)
        wd = day.weekday()
        traffic = int(round(2050 * TRAFFIC_WD[wd] * rng.normal(1, 0.03)))
        cells, probs = [], []
        for arm in ("control", "treatment"):
            for dev, p_dev in (("mobile", 0.68), ("desktop", 0.32)):
                for cust, p_cust in (("new", 0.55), ("returning", 0.45)):
                    cells.append((arm, dev, cust))
                    probs.append(0.5 * p_dev * p_cust)
        assigned = rng.multinomial(traffic, probs)
        for (arm, dev, cust), n in zip(cells, assigned):
            n = int(n)
            p = BASE[(dev, cust)] * 0.92 * CONV_WD[wd]
            if arm == "treatment":
                novelty = 1 + 0.04 * np.exp(-d / 7)
                p *= EFFECT[(dev, cust)] * novelty
            conv = int(rng.binomial(n, p))
            aov_mean = 4200 if cust == "new" else 5400
            sigma = 0.55
            mu = np.log(aov_mean) - sigma ** 2 / 2
            revenue = (np.round(rng.lognormal(mu, sigma, conv)).astype(int)
                       if conv else np.array([], dtype=int))
            refunded = int(rng.binomial(
                conv, 0.032 if arm == "control" else 0.034)) if conv else 0
            errors = int(rng.binomial(
                n, 0.008 if arm == "control" else 0.009))
            lat_mean = (1650 if dev == "mobile" else 1180) + \
                (70 if arm == "treatment" else 0)
            latency = np.clip(rng_lat.normal(lat_mean, 420, n), 300, None)
            latency = np.round(latency).astype(int)
            rows.append({
                "experiment_id": "EXP-01-checkout",
                "date": day.isoformat(),
                "weekday": day.strftime("%a"),
                "arm": arm,
                "device": dev,
                "customer_type": cust,
                "assigned_visitors": n,
                "conversions": conv,
                "revenue_pkr": int(revenue.sum()),
                "revenue_sumsq_pkr2": int((revenue.astype(np.int64) ** 2).sum()),
                "refunded_orders": refunded,
                "page_errors": errors,
                "latency_sum_ms": int(latency.sum()),
                "latency_sumsq_ms2": int((latency.astype(np.int64) ** 2).sum()),
            })

    fields = list(rows[0].keys())
    with open(RAW / "daily_segments_SAMPLE.csv", "w", newline="",
              encoding="utf-8") as fh:
        w = csv.DictWriter(fh, fieldnames=fields)
        w.writeheader()
        w.writerows(rows)

    # EXP-02 (broken assignment) and EXP-03 (underpowered): fixed SAMPLE
    # counts, planted so the SRM check and the inconclusive verdict are
    # demonstrated on numbers a reader can verify by hand.
    others = [
        # experiment, arm, assigned, conversions, planned split, note
        ("EXP-02-banner-BROKEN", "control", 12480, 612, 0.50,
         "assignment bug: bot filter dropped treatment visitors"),
        ("EXP-02-banner-BROKEN", "treatment", 11520, 590, 0.50,
         "assignment bug: bot filter dropped treatment visitors"),
        ("EXP-03-shipping-threshold", "control", 1850, 92, 0.50,
         "stopped after 2 days for a sale event; underpowered"),
        ("EXP-03-shipping-threshold", "treatment", 1830, 103, 0.50,
         "stopped after 2 days for a sale event; underpowered"),
    ]
    with open(RAW / "other_experiments_SAMPLE.csv", "w", newline="",
              encoding="utf-8") as fh:
        w = csv.writer(fh)
        w.writerow(["experiment_id", "arm", "assigned_visitors",
                    "conversions", "planned_treatment_share", "note"])
        w.writerows(others)

    manifest = {
        "sample": True,
        "business": "Hazara Bazaar Online, Abbottabad (fictional)",
        "seed": 48,
        "main_experiment": {
            "id": "EXP-01-checkout",
            "change": "one-page checkout (treatment) vs three-step "
                      "checkout (control)",
            "start": START.isoformat(),
            "days": DAYS,
            "randomisation_unit": "visitor",
            "planned_treatment_share": 0.5,
            "primary_metric": "conversion rate (orders / assigned visitors)",
            "design_baseline_rate": 0.048,
            "mde_relative": 0.10,
            "alpha_two_sided": 0.05,
            "power": 0.80,
            "expected_visitors_per_day": 2050,
        },
        "guardrail_margins": {
            "refund_rate_pp": 1.5,
            "page_error_rate_pp": 0.5,
            "mean_latency_ms": 200,
        },
        "planted_truth_demo_only": {
            "base_conversion_by_segment": {
                f"{k[0]}/{k[1]}": round(v * 0.92, 4) for k, v in BASE.items()},
            "treatment_multiplier_by_segment": {
                f"{k[0]}/{k[1]}": v for k, v in EFFECT.items()},
            "novelty": "+4% relative in week 1, decaying exp(-day/7)",
            "refund_rate": {"control": 0.032, "treatment": 0.034},
            "page_error_rate": {"control": 0.008, "treatment": 0.009},
            "latency_shift_ms": 70,
        },
    }
    (RAW / "data_manifest.json").write_text(
        json.dumps(manifest, indent=2) + "\n", encoding="utf-8")
    total = sum(r["assigned_visitors"] for r in rows)
    print(f"wrote {len(rows)} daily segment rows, {total:,} assigned "
          f"visitors (EXP-01) + EXP-02/EXP-03 summary rows (SAMPLE)")


if __name__ == "__main__":
    main()
