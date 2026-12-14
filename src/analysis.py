#!/usr/bin/env python3
"""P48 experiment analysis: design check, SRM, primary/secondary/
guardrail tests, segments with Holm correction, peeking simulation.

Reads only the SAMPLE aggregates + manifest design parameters (never
the planted truth). Writes:
  outputs/experiment_summary.json   every headline, one source
  outputs/results_SAMPLE.csv        one row per metric tested
  outputs/segments_SAMPLE.csv       segment effects, raw + adjusted p
  outputs/daily_SAMPLE.csv          daily + cumulative primary result

Methods (see docs/method.md): two-proportion z-test (pooled SE for
the test, unpooled SE for the CI), Welch t-test from sufficient
statistics for revenue-per-visitor and latency, chi-square SRM test,
Holm step-down for the 4 segment tests, normal-approximation sample
size, Monte-Carlo peeking simulation under the null (seed 48).

Run: python3 src/analysis.py
"""
import csv
import json
import math
from collections import defaultdict
from pathlib import Path

import numpy as np
from scipy import stats

ROOT = Path(__file__).resolve().parents[1]
RAW, OUT = ROOT / "data" / "raw", ROOT / "outputs"
Z95 = float(stats.norm.ppf(0.975))


def sample_size(p1, mde_rel, alpha=0.05, power=0.80):
    """Visitors per arm, equal allocation, two-sided two-proportion
    normal approximation (pooled variance under H0, unpooled under H1)."""
    p2 = p1 * (1 + mde_rel)
    pbar = (p1 + p2) / 2
    za = stats.norm.ppf(1 - alpha / 2)
    zb = stats.norm.ppf(power)
    n = (za * math.sqrt(2 * pbar * (1 - pbar))
         + zb * math.sqrt(p1 * (1 - p1) + p2 * (1 - p2))) ** 2 / (p2 - p1) ** 2
    return math.ceil(n)


def power_at(p1, rel_lift, n_per_arm, alpha=0.05):
    p2 = p1 * (1 + rel_lift)
    pbar = (p1 + p2) / 2
    za = stats.norm.ppf(1 - alpha / 2)
    se0 = math.sqrt(2 * pbar * (1 - pbar) / n_per_arm)
    se1 = math.sqrt((p1 * (1 - p1) + p2 * (1 - p2)) / n_per_arm)
    return float(stats.norm.cdf(((p2 - p1) - za * se0) / se1))


def prop_test(n_c, x_c, n_t, x_t):
    """Two-proportion z-test; CI uses the unpooled SE."""
    p_c, p_t = x_c / n_c, x_t / n_t
    diff = p_t - p_c
    p_pool = (x_c + x_t) / (n_c + n_t)
    se_pool = math.sqrt(p_pool * (1 - p_pool) * (1 / n_c + 1 / n_t))
    se = math.sqrt(p_c * (1 - p_c) / n_c + p_t * (1 - p_t) / n_t)
    z = diff / se_pool
    return {
        "n_control": n_c, "x_control": x_c, "rate_control": p_c,
        "n_treatment": n_t, "x_treatment": x_t, "rate_treatment": p_t,
        "diff": diff, "rel_lift": diff / p_c if p_c else None,
        "se_diff": se, "z": z, "p_value": float(2 * stats.norm.sf(abs(z))),
        "ci_low": diff - Z95 * se, "ci_high": diff + Z95 * se,
    }


def welch_from_sums(n_c, sum_c, sumsq_c, n_t, sum_t, sumsq_t):
    """Welch t-test from sufficient statistics (exact, no raw rows)."""
    m_c, m_t = sum_c / n_c, sum_t / n_t
    v_c = (sumsq_c - n_c * m_c ** 2) / (n_c - 1)
    v_t = (sumsq_t - n_t * m_t ** 2) / (n_t - 1)
    se = math.sqrt(v_c / n_c + v_t / n_t)
    t = (m_t - m_c) / se
    df = ((v_c / n_c + v_t / n_t) ** 2
          / ((v_c / n_c) ** 2 / (n_c - 1) + (v_t / n_t) ** 2 / (n_t - 1)))
    crit = float(stats.t.ppf(0.975, df))
    return {
        "n_control": n_c, "mean_control": m_c, "sd_control": math.sqrt(v_c),
        "n_treatment": n_t, "mean_treatment": m_t,
        "sd_treatment": math.sqrt(v_t),
        "diff": m_t - m_c, "rel_lift": (m_t - m_c) / m_c,
        "se_diff": se, "t": t, "df": df,
        "p_value": float(2 * stats.t.sf(abs(t), df)),
        "ci_low": (m_t - m_c) - crit * se,
        "ci_high": (m_t - m_c) + crit * se,
    }


def srm(n_c, n_t, planned_treatment_share=0.5):
    total = n_c + n_t
    e_t = total * planned_treatment_share
    e_c = total - e_t
    chi2 = (n_c - e_c) ** 2 / e_c + (n_t - e_t) ** 2 / e_t
    return {"n_control": n_c, "n_treatment": n_t,
            "observed_treatment_share": n_t / total,
            "planned_treatment_share": planned_treatment_share,
            "chi2": chi2, "p_value": float(stats.chi2.sf(chi2, 1))}


def holm(pvals):
    """Holm step-down adjusted p-values, returned in input order."""
    m = len(pvals)
    order = sorted(range(m), key=lambda i: pvals[i])
    adj, running = [0.0] * m, 0.0
    for rank, i in enumerate(order):
        running = max(running, (m - rank) * pvals[i])
        adj[i] = min(1.0, running)
    return adj


def agg(rows, **match):
    sel = [r for r in rows if all(r[k] == v for k, v in match.items())]
    keys = ["assigned_visitors", "conversions", "revenue_pkr",
            "revenue_sumsq_pkr2", "refunded_orders", "page_errors",
            "latency_sum_ms", "latency_sumsq_ms2"]
    return {k: sum(r[k] for r in sel) for k in keys}


def peeking_simulation(days=35, n_per_arm_day=1030, p=0.05,
                       sims=20000, seed=48):
    """Under a true null, how often does daily peeking at p<0.05
    produce at least one 'significant' day? Vectorised increments."""
    rng = np.random.default_rng(seed)
    hits_any = hits_final = 0
    batch = 2000
    for _ in range(sims // batch):
        inc_c = rng.binomial(n_per_arm_day, p, (batch, days))
        inc_t = rng.binomial(n_per_arm_day, p, (batch, days))
        cum_c, cum_t = np.cumsum(inc_c, 1), np.cumsum(inc_t, 1)
        n = n_per_arm_day * np.arange(1, days + 1)
        p_c, p_t = cum_c / n, cum_t / n
        p_pool = (cum_c + cum_t) / (2 * n)
        se = np.sqrt(p_pool * (1 - p_pool) * 2 / n)
        z = np.abs(p_t - p_c) / se
        hits_any += int((z > Z95).any(1).sum())
        hits_final += int((z[:, -1] > Z95).sum())
    return {"sims": sims, "days": days,
            "false_positive_if_peek_daily": hits_any / sims,
            "false_positive_final_only": hits_final / sims,
            "bonferroni_alpha_per_look": 0.05 / days,
            "bonferroni_z_threshold": float(
                stats.norm.ppf(1 - 0.05 / days / 2))}


def main():
    manifest = json.loads((RAW / "data_manifest.json").read_text("utf-8"))
    design = manifest["main_experiment"]
    margins = manifest["guardrail_margins"]
    with open(RAW / "daily_segments_SAMPLE.csv", newline="",
              encoding="utf-8") as fh:
        rows = list(csv.DictReader(fh))
    for r in rows:
        for k in ("assigned_visitors", "conversions", "revenue_pkr",
                  "revenue_sumsq_pkr2", "refunded_orders", "page_errors",
                  "latency_sum_ms", "latency_sumsq_ms2"):
            r[k] = int(r[k])

    C, T = agg(rows, arm="control"), agg(rows, arm="treatment")
    primary = prop_test(C["assigned_visitors"], C["conversions"],
                        T["assigned_visitors"], T["conversions"])
    srm_main = srm(C["assigned_visitors"], T["assigned_visitors"])
    rpv = welch_from_sums(C["assigned_visitors"], C["revenue_pkr"],
                          C["revenue_sumsq_pkr2"], T["assigned_visitors"],
                          T["revenue_pkr"], T["revenue_sumsq_pkr2"])
    aov = {"control": C["revenue_pkr"] / C["conversions"],
           "treatment": T["revenue_pkr"] / T["conversions"]}
    aov["diff"] = aov["treatment"] - aov["control"]

    guardrails = {
        "refund_rate": prop_test(C["conversions"], C["refunded_orders"],
                                 T["conversions"], T["refunded_orders"]),
        "page_error_rate": prop_test(C["assigned_visitors"],
                                     C["page_errors"],
                                     T["assigned_visitors"],
                                     T["page_errors"]),
        "mean_latency_ms": welch_from_sums(
            C["assigned_visitors"], C["latency_sum_ms"],
            C["latency_sumsq_ms2"], T["assigned_visitors"],
            T["latency_sum_ms"], T["latency_sumsq_ms2"]),
    }
    guardrails["refund_rate"]["margin_pp"] = margins["refund_rate_pp"]
    guardrails["page_error_rate"]["margin_pp"] = margins["page_error_rate_pp"]
    guardrails["mean_latency_ms"]["margin"] = margins["mean_latency_ms"]
    for key in ("refund_rate", "page_error_rate"):
        g = guardrails[key]
        g["within_margin"] = bool(g["ci_high"] * 100 <= g["margin_pp"])
    g = guardrails["mean_latency_ms"]
    g["within_margin"] = bool(g["ci_high"] <= g["margin"])

    # Segments: device and customer type (4 pre-registered cuts).
    seg_defs = [("mobile", {"device": "mobile"}),
                ("desktop", {"device": "desktop"}),
                ("new", {"customer_type": "new"}),
                ("returning", {"customer_type": "returning"})]
    segments = []
    for name, match in seg_defs:
        c = agg(rows, arm="control", **match)
        t = agg(rows, arm="treatment", **match)
        r = prop_test(c["assigned_visitors"], c["conversions"],
                      t["assigned_visitors"], t["conversions"])
        r["segment"] = name
        segments.append(r)
    adj = holm([s["p_value"] for s in segments])
    for s, a in zip(segments, adj):
        s["p_holm"] = a
        s["p_bonferroni"] = min(1.0, 4 * s["p_value"])
    # Interaction: is the mobile effect really bigger than desktop?
    mob, desk = segments[0], segments[1]
    int_diff = mob["diff"] - desk["diff"]
    int_se = math.sqrt(mob["se_diff"] ** 2 + desk["se_diff"] ** 2)
    interaction = {"contrast": "mobile diff - desktop diff",
                   "diff": int_diff, "se": int_se, "z": int_diff / int_se,
                   "p_value": float(2 * stats.norm.sf(abs(int_diff / int_se)))}

    # Daily + cumulative (the peeking picture, on the real SAMPLE data).
    dates = sorted({r["date"] for r in rows})
    daily, cum = [], defaultdict(int)
    for date in dates:
        c = agg([r for r in rows if r["date"] == date], arm="control")
        t = agg([r for r in rows if r["date"] == date], arm="treatment")
        cum["n_c"] += c["assigned_visitors"]; cum["x_c"] += c["conversions"]
        cum["n_t"] += t["assigned_visitors"]; cum["x_t"] += t["conversions"]
        cumr = prop_test(cum["n_c"], cum["x_c"], cum["n_t"], cum["x_t"])
        daily.append({
            "date": date,
            "weekday": next(r["weekday"] for r in rows if r["date"] == date),
            "n_control": c["assigned_visitors"],
            "conv_control": c["conversions"],
            "rate_control": c["conversions"] / c["assigned_visitors"],
            "n_treatment": t["assigned_visitors"],
            "conv_treatment": t["conversions"],
            "rate_treatment": t["conversions"] / t["assigned_visitors"],
            "cum_diff_pp": cumr["diff"] * 100,
            "cum_rel_lift_pct": cumr["rel_lift"] * 100,
            "cum_z": cumr["z"], "cum_p": cumr["p_value"],
            "cum_ci_low_pp": cumr["ci_low"] * 100,
            "cum_ci_high_pp": cumr["ci_high"] * 100,
        })
    weekly = []
    for wk in range(5):
        wk_dates = set(dates[wk * 7:(wk + 1) * 7])
        sel = [r for r in rows if r["date"] in wk_dates]
        c, t = agg(sel, arm="control"), agg(sel, arm="treatment")
        r = prop_test(c["assigned_visitors"], c["conversions"],
                      t["assigned_visitors"], t["conversions"])
        r["week"] = wk + 1
        weekly.append(r)
    first_sig_day = next((i + 1 for i, d in enumerate(daily)
                          if d["cum_p"] < 0.05), None)

    # Design arithmetic.
    n_req = sample_size(design["design_baseline_rate"],
                        design["mde_relative"], design["alpha_two_sided"],
                        design["power"])
    design_out = {
        **design,
        "required_n_per_arm": n_req,
        "required_total": 2 * n_req,
        "planned_days_at_expected_traffic": math.ceil(
            2 * n_req / design["expected_visitors_per_day"]),
        "actual_days": len(dates),
        "actual_n_per_arm_min": min(C["assigned_visitors"],
                                    T["assigned_visitors"]),
        "power_at_mde_actual_n": power_at(
            design["design_baseline_rate"], design["mde_relative"],
            min(C["assigned_visitors"], T["assigned_visitors"])),
        "power_curve": [
            {"rel_lift": lift,
             "power": power_at(design["design_baseline_rate"], lift, n_req)}
            for lift in (0.02, 0.04, 0.06, 0.08, 0.10, 0.12, 0.15, 0.20)],
        "sensitivity_n_per_arm": {
            str(mde): sample_size(design["design_baseline_rate"], mde)
            for mde in (0.05, 0.08, 0.10, 0.12, 0.15)},
    }

    # Other experiments: broken (SRM) and underpowered (inconclusive).
    with open(RAW / "other_experiments_SAMPLE.csv", newline="",
              encoding="utf-8") as fh:
        others = list(csv.DictReader(fh))
    other_out = {}
    for exp in sorted({r["experiment_id"] for r in others}):
        c = next(r for r in others
                 if r["experiment_id"] == exp and r["arm"] == "control")
        t = next(r for r in others
                 if r["experiment_id"] == exp and r["arm"] == "treatment")
        entry = {
            "srm": srm(int(c["assigned_visitors"]),
                       int(t["assigned_visitors"]),
                       float(c["planned_treatment_share"])),
            "primary": prop_test(int(c["assigned_visitors"]),
                                 int(c["conversions"]),
                                 int(t["assigned_visitors"]),
                                 int(t["conversions"])),
            "note": c["note"],
        }
        entry["required_n_per_arm_mde10"] = sample_size(
            entry["primary"]["rate_control"], 0.10)
        entry["achieved_power_mde10"] = power_at(
            entry["primary"]["rate_control"], 0.10,
            min(int(c["assigned_visitors"]), int(t["assigned_visitors"])))
        other_out[exp] = entry

    # Pre-registered decision rule, applied mechanically.
    rule = {
        "srm_p_above_0.001": bool(srm_main["p_value"] > 0.001),
        "primary_p_below_0.05": bool(primary["p_value"] < 0.05),
        "primary_ci_excludes_zero": bool(primary["ci_low"] > 0),
        "guardrails_within_margins": bool(
            all(g["within_margin"] for g in guardrails.values())),
    }
    decision = "SHIP" if all(rule.values()) else "DO NOT SHIP"

    summary = {
        "sample": True,
        "business": manifest["business"],
        "experiment": "EXP-01-checkout",
        "period": {"start": dates[0], "end": dates[-1], "days": len(dates)},
        "design": design_out,
        "srm": srm_main,
        "primary_conversion": primary,
        "revenue_per_visitor": rpv,
        "aov_pkr": aov,
        "guardrails": guardrails,
        "segments": segments,
        "interaction_device": interaction,
        "weekly": weekly,
        "first_cumulative_significant_day": first_sig_day,
        "peeking": peeking_simulation(),
        "other_experiments": other_out,
        "decision_rule_checks": rule,
        "decision": decision,
    }
    OUT.mkdir(parents=True, exist_ok=True)
    (OUT / "experiment_summary.json").write_text(
        json.dumps(summary, indent=2) + "\n", encoding="utf-8")

    def pct(x):
        return round(x * 100, 4)

    result_rows = [
        ["primary_conversion_rate_pct", pct(primary["rate_control"]),
         pct(primary["rate_treatment"]), pct(primary["diff"]),
         pct(primary["ci_low"]), pct(primary["ci_high"]),
         round(primary["p_value"], 6), "two-proportion z"],
        ["revenue_per_visitor_pkr", round(rpv["mean_control"], 2),
         round(rpv["mean_treatment"], 2), round(rpv["diff"], 2),
         round(rpv["ci_low"], 2), round(rpv["ci_high"], 2),
         round(rpv["p_value"], 6), "Welch t"],
        ["aov_pkr_descriptive", round(aov["control"], 2),
         round(aov["treatment"], 2), round(aov["diff"], 2),
         "", "", "", "descriptive only (post-treatment subset)"],
        ["guardrail_refund_rate_pct",
         pct(guardrails["refund_rate"]["rate_control"]),
         pct(guardrails["refund_rate"]["rate_treatment"]),
         pct(guardrails["refund_rate"]["diff"]),
         pct(guardrails["refund_rate"]["ci_low"]),
         pct(guardrails["refund_rate"]["ci_high"]),
         round(guardrails["refund_rate"]["p_value"], 6),
         "two-proportion z; margin +1.5pp on CI upper bound"],
        ["guardrail_page_error_rate_pct",
         pct(guardrails["page_error_rate"]["rate_control"]),
         pct(guardrails["page_error_rate"]["rate_treatment"]),
         pct(guardrails["page_error_rate"]["diff"]),
         pct(guardrails["page_error_rate"]["ci_low"]),
         pct(guardrails["page_error_rate"]["ci_high"]),
         round(guardrails["page_error_rate"]["p_value"], 6),
         "two-proportion z; margin +0.5pp on CI upper bound"],
        ["guardrail_mean_latency_ms",
         round(guardrails["mean_latency_ms"]["mean_control"], 1),
         round(guardrails["mean_latency_ms"]["mean_treatment"], 1),
         round(guardrails["mean_latency_ms"]["diff"], 1),
         round(guardrails["mean_latency_ms"]["ci_low"], 1),
         round(guardrails["mean_latency_ms"]["ci_high"], 1),
         round(guardrails["mean_latency_ms"]["p_value"], 6),
         "Welch t; margin +200ms on CI upper bound"],
    ]
    with open(OUT / "results_SAMPLE.csv", "w", newline="",
              encoding="utf-8") as fh:
        w = csv.writer(fh)
        w.writerow(["metric", "control", "treatment", "diff_t_minus_c",
                    "ci95_low", "ci95_high", "p_value", "method"])
        w.writerows(result_rows)

    with open(OUT / "segments_SAMPLE.csv", "w", newline="",
              encoding="utf-8") as fh:
        w = csv.writer(fh)
        w.writerow(["segment", "n_control", "conv_control", "rate_c_pct",
                    "n_treatment", "conv_treatment", "rate_t_pct",
                    "diff_pp", "rel_lift_pct", "ci95_low_pp",
                    "ci95_high_pp", "p_raw", "p_holm", "p_bonferroni"])
        for s in segments:
            w.writerow([s["segment"], s["n_control"], s["x_control"],
                        pct(s["rate_control"]), s["n_treatment"],
                        s["x_treatment"], pct(s["rate_treatment"]),
                        pct(s["diff"]), round(s["rel_lift"] * 100, 2),
                        pct(s["ci_low"]), pct(s["ci_high"]),
                        round(s["p_value"], 6), round(s["p_holm"], 6),
                        round(s["p_bonferroni"], 6)])

    with open(OUT / "daily_SAMPLE.csv", "w", newline="",
              encoding="utf-8") as fh:
        w = csv.DictWriter(fh, fieldnames=list(daily[0].keys()))
        w.writeheader()
        for d in daily:
            w.writerow({k: (round(v, 6) if isinstance(v, float) else v)
                        for k, v in d.items()})

    print(f"EXP-01: n={C['assigned_visitors']:,}/{T['assigned_visitors']:,} "
          f"conv {primary['rate_control']:.2%} -> "
          f"{primary['rate_treatment']:.2%} "
          f"({primary['rel_lift']:+.1%} rel, p={primary['p_value']:.4f}); "
          f"SRM p={srm_main['p_value']:.3f}; decision={decision}")


if __name__ == "__main__":
    main()
