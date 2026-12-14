#!/usr/bin/env python3
"""Input validation shared by build_db.py and analysis.py (P48).

Every aggregate row is checked BEFORE anything is written or any
statistic is computed: exact columns, strict integers (no silent
CAST/truncation), governed arm/device/customer values, real ISO
dates with matching weekday, contiguous run dates, count ordering
(conversions <= assigned, refunds <= conversions, page errors <=
assigned) and sums-of-squares consistency (a sumsq smaller than
sum^2/n cannot come from real per-visitor values and would corrupt
every Welch t-test). Identical re-landed rows are absorbed and
counted; a conflicting row under the same key fails cleanly.
Unknown segment values fail by name instead of being silently
dropped from the segment cuts.
"""
import re
from datetime import date, timedelta

DAILY_COLUMNS = ["experiment_id", "date", "weekday", "arm", "device",
                 "customer_type", "assigned_visitors", "conversions",
                 "revenue_pkr", "revenue_sumsq_pkr2", "refunded_orders",
                 "page_errors", "latency_sum_ms", "latency_sumsq_ms2"]
OTHER_COLUMNS = ["experiment_id", "arm", "assigned_visitors",
                 "conversions", "planned_treatment_share", "note"]
INT_COLUMNS = ["assigned_visitors", "conversions", "revenue_pkr",
               "revenue_sumsq_pkr2", "refunded_orders", "page_errors",
               "latency_sum_ms", "latency_sumsq_ms2"]
ARMS = ("control", "treatment")
DEVICES = ("mobile", "desktop")
CUSTOMER_TYPES = ("new", "returning")
_INT = re.compile(r"^-?\d+$")


def _columns(rows, expected, filename):
    if not rows:
        raise ValueError(f"{filename}: no data rows")
    got = list(rows[0].keys())
    if sorted(got) != sorted(expected):
        raise ValueError(
            f"{filename}: columns {got} do not match expected "
            f"{expected} (missing {sorted(set(expected) - set(got))}, "
            f"extra {sorted(set(got) - set(expected))})")


def _int(row, col, filename, line):
    raw = row[col]
    if raw is None or not _INT.match(str(raw).strip()):
        raise ValueError(
            f"{filename} line {line}: {col}={raw!r} is not an integer")
    value = int(str(raw).strip())
    if value < 0:
        raise ValueError(
            f"{filename} line {line}: {col}={value} is negative")
    return value


def validate_daily(rows, experiment_id,
                   filename="daily_segments_SAMPLE.csv"):
    """Return (clean_rows, absorbed_duplicates) with ints typed."""
    _columns(rows, DAILY_COLUMNS, filename)
    clean, seen, absorbed = [], {}, 0
    for i, row in enumerate(rows, start=2):
        if row["experiment_id"] != experiment_id:
            raise ValueError(
                f"{filename} line {i}: experiment_id "
                f"{row['experiment_id']!r} is not the main experiment "
                f"{experiment_id!r}; other experiments belong in "
                f"other_experiments_SAMPLE.csv, never mixed in")
        try:
            day = date.fromisoformat(row["date"])
        except (TypeError, ValueError):
            raise ValueError(
                f"{filename} line {i}: date {row['date']!r} is not "
                f"an ISO date") from None
        if row["weekday"] != day.strftime("%a"):
            raise ValueError(
                f"{filename} line {i}: weekday {row['weekday']!r} "
                f"does not match date {row['date']} "
                f"({day.strftime('%a')})")
        for col, allowed in (("arm", ARMS), ("device", DEVICES),
                             ("customer_type", CUSTOMER_TYPES)):
            if row[col] not in allowed:
                raise ValueError(
                    f"{filename} line {i}: {col} {row[col]!r} is not "
                    f"one of {allowed}; unknown values are refused, "
                    f"never silently dropped from a segment cut")
        r = {k: row[k] for k in ("experiment_id", "date", "weekday",
                                 "arm", "device", "customer_type")}
        for col in INT_COLUMNS:
            r[col] = _int(row, col, filename, i)
        if r["conversions"] > r["assigned_visitors"]:
            raise ValueError(
                f"{filename} line {i}: conversions "
                f"{r['conversions']} > assigned_visitors "
                f"{r['assigned_visitors']}")
        if r["refunded_orders"] > r["conversions"]:
            raise ValueError(
                f"{filename} line {i}: refunded_orders "
                f"{r['refunded_orders']} > conversions "
                f"{r['conversions']}")
        if r["page_errors"] > r["assigned_visitors"]:
            raise ValueError(
                f"{filename} line {i}: page_errors "
                f"{r['page_errors']} > assigned_visitors "
                f"{r['assigned_visitors']}")
        if r["conversions"] == 0 and (r["revenue_pkr"] != 0
                                      or r["revenue_sumsq_pkr2"] != 0):
            raise ValueError(
                f"{filename} line {i}: revenue with zero conversions")
        if (r["conversions"] > 0 and r["revenue_sumsq_pkr2"]
                * r["conversions"] < r["revenue_pkr"] ** 2):
            raise ValueError(
                f"{filename} line {i}: revenue_sumsq_pkr2 is "
                f"impossibly small for revenue_pkr over "
                f"{r['conversions']} orders (sumsq < sum^2/n); the "
                f"Welch variance would be corrupted")
        if r["assigned_visitors"] == 0 and (r["latency_sum_ms"] != 0
                                            or r["latency_sumsq_ms2"] != 0):
            raise ValueError(
                f"{filename} line {i}: latency with zero assigned "
                f"visitors")
        if (r["assigned_visitors"] > 0 and r["latency_sumsq_ms2"]
                * r["assigned_visitors"] < r["latency_sum_ms"] ** 2):
            raise ValueError(
                f"{filename} line {i}: latency_sumsq_ms2 is "
                f"impossibly small for latency_sum_ms over "
                f"{r['assigned_visitors']} visitors (sumsq < sum^2/n)")
        key = (r["date"], r["arm"], r["device"], r["customer_type"])
        if key in seen:
            if seen[key] == r:
                absorbed += 1
                continue
            raise ValueError(
                f"{filename} line {i}: conflicting duplicate row for "
                f"date/arm/device/customer_type {key}")
        seen[key] = r
        clean.append(r)
    dates = sorted({r["date"] for r in clean})
    for prev, cur in zip(dates, dates[1:]):
        if date.fromisoformat(cur) - date.fromisoformat(prev) \
                != timedelta(days=1):
            raise ValueError(
                f"{filename}: run dates are not contiguous "
                f"({prev} -> {cur}); weekly grouping would be wrong")
    for d in dates:
        for arm in ARMS:
            n = sum(r["assigned_visitors"] for r in clean
                    if r["date"] == d and r["arm"] == arm)
            if n <= 0:
                raise ValueError(
                    f"{filename}: no assigned {arm} visitors on {d}")
    return clean, absorbed


def validate_others(rows, filename="other_experiments_SAMPLE.csv"):
    """Return (clean_rows, absorbed_duplicates) with numbers typed."""
    _columns(rows, OTHER_COLUMNS, filename)
    clean, seen, absorbed = [], {}, 0
    for i, row in enumerate(rows, start=2):
        if row["arm"] not in ARMS:
            raise ValueError(
                f"{filename} line {i}: arm {row['arm']!r} is not one "
                f"of {ARMS}")
        r = {"experiment_id": row["experiment_id"], "arm": row["arm"],
             "note": row["note"]}
        r["assigned_visitors"] = _int(row, "assigned_visitors",
                                      filename, i)
        r["conversions"] = _int(row, "conversions", filename, i)
        try:
            share = float(row["planned_treatment_share"])
        except (TypeError, ValueError):
            raise ValueError(
                f"{filename} line {i}: planned_treatment_share "
                f"{row['planned_treatment_share']!r} is not a number"
            ) from None
        if not 0 < share < 1:
            raise ValueError(
                f"{filename} line {i}: planned_treatment_share "
                f"{share} is outside (0, 1)")
        r["planned_treatment_share"] = share
        if r["assigned_visitors"] <= 0:
            raise ValueError(
                f"{filename} line {i}: assigned_visitors must be > 0")
        if r["conversions"] > r["assigned_visitors"]:
            raise ValueError(
                f"{filename} line {i}: conversions "
                f"{r['conversions']} > assigned_visitors "
                f"{r['assigned_visitors']}")
        key = (r["experiment_id"], r["arm"])
        if key in seen:
            if seen[key] == r:
                absorbed += 1
                continue
            raise ValueError(
                f"{filename} line {i}: conflicting duplicate row for "
                f"{key}")
        seen[key] = r
        clean.append(r)
    for exp in sorted({r["experiment_id"] for r in clean}):
        arms = {r["arm"]: r for r in clean
                if r["experiment_id"] == exp}
        if set(arms) != set(ARMS):
            raise ValueError(
                f"{filename}: {exp} must have exactly one control "
                f"and one treatment row, got {sorted(arms)}")
        if arms["control"]["planned_treatment_share"] \
                != arms["treatment"]["planned_treatment_share"]:
            raise ValueError(
                f"{filename}: {exp} planned_treatment_share differs "
                f"between arms")
    return clean, absorbed
