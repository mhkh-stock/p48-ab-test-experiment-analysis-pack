#!/usr/bin/env python3
"""P48 experiment analysis: design check, SRM, primary/secondary/
guardrail tests, segments with Holm correction, peeking simulation.

Reads only the SAMPLE aggregates + manifest design parameters (never
the planted truth). Inputs are validated first (src/validate.py):
unknown arms/segments, duplicate keys, impossible sums of squares
and non-contiguous dates fail cleanly instead of silently changing
a headline. Writes:
  outputs/experiment_summary.json   every headline, one source
  outputs/results_SAMPLE.csv        one row per metric tested
  outputs/segments_SAMPLE.csv       segment effects, raw + adjusted p
  outputs/daily_SAMPLE.csv          daily + cumulative primary result

Methods (see docs/method.md): two-proportion z-test (pooled SE for
the test, unpooled SE for the diff CI, log risk-ratio CI for the
relative lift), Welch t-test from sufficient statistics for
revenue-per-visitor and latency, chi-square SRM test, Holm
step-down for the segment tests, normal-approximation sample size,
Monte-Carlo peeking simulation under the null (seed 48).

Run: python3 src/analysis.py
"""
import csv
import json
import math
import sys
from collections import defaultdict
from pathlib import Path

import numpy as np
from scipy import stats

sys.path.insert(0, str(Path(__file__).resolve().parent))
from validate import validate_daily, validate_others

ROOT = Path(__file__).resolve().parents[1]
RAW, OUT = ROOT / "data" / "raw", ROOT / "outputs"
Z95 = float(stats.norm.ppf(0.975))


def _check_design(p1, mde_rel, alpha, power):
    if not 0 < p1 < 1:
        raise ValueError(f"baseline rate {p1} is outside (0, 1)")
    if mde_rel <= 0 or p1 * (1 + mde_rel) >= 1:
        raise ValueError(f"MDE {mde_rel} at baseline {p1} is invalid")
    if not 0 < alpha < 1 or not 0 < power < 1:
        raise ValueError(f"alpha {alpha} / power {power} outside (0, 1)")


def sample_size(p1, mde_rel, alpha=0.05, power=0.80):
    """Visitors per arm, equal allocation, two-sided two-proportion
    normal approximation (pooled variance under H0, unpooled under H1)."""
    _check_design(p1, mde_rel, alpha, power)
    p2 = p1 * (1 + mde_rel)
    pbar = (p1 + p2) / 2
    za = stats.norm.ppf(1 - alpha / 2)
    zb = stats.norm.ppf(power)
    n = (za * math.sqrt(2 * pbar * (1 - pbar))
         + zb * math.sqrt(p1 * (1 - p1) + p2 * (1 - p2))) ** 2 / (p2 - p1) ** 2
    return math.ceil(n)


def power_at(p1, rel_lift, n_per_arm, alpha=0.05):
    """Two-sided power: BOTH rejection tails (a result significant
    in the wrong direction is still a rejection)."""
    _check_design(p1, abs(rel_lift) if rel_lift else 0.01, alpha, 0.8)
    if n_per_arm <= 0:
        raise ValueError("n_per_arm must be > 0")
    p2 = p1 * (1 + rel_lift)
    pbar = (p1 + p2) / 2
    za = stats.norm.ppf(1 - alpha / 2)
    se0 = math.sqrt(2 * pbar * (1 - pbar) / n_per_arm)
    se1 = math.sqrt((p1 * (1 - p1) + p2 * (1 - p2)) / n_per_arm)
    return float(stats.norm.cdf(((p2 - p1) - za * se0) / se1)
                 + stats.norm.cdf((-(p2 - p1) - za * se0) / se1))


def prop_test(n_c, x_c, n_t, x_t):
    """Two-proportion z-test; diff CI uses the unpooled SE, relative
    lift CI uses the log risk-ratio SE. Degenerate arms (zero or
    all conversions in both arms) give diff 0, p=1, never a crash;
    a zero control rate gives rel_lift None (undefined, not inf)."""
    if n_c <= 0 or n_t <= 0:
        raise ValueError("both arms need assigned visitors > 0")
    if not 0 <= x_c <= n_c or not 0 <= x_t <= n_t:
        raise ValueError("conversions outside [0, assigned]")
    p_c, p_t = x_c / n_c, x_t / n_t
    diff = p_t - p_c
    p_pool = (x_c + x_t) / (n_c + n_t)
    se_pool = math.sqrt(p_pool * (1 - p_pool) * (1 / n_c + 1 / n_t))
    se = math.sqrt(p_c * (1 - p_c) / n_c + p_t * (1 - p_t) / n_t)
    z = diff / se_pool if se_pool > 0 else 0.0
    rel = diff / p_c if p_c > 0 else None
    if x_c > 0 and x_t > 0:
        se_log = math.sqrt((1 - p_c) / x_c + (1 - p_t) / x_t)
        log_rr = math.log(p_t / p_c)
        rel_low = math.exp(log_rr - Z95 * se_log) - 1
        rel_high = math.exp(log_rr + Z95 * se_log) - 1
    else:
        rel_low = rel_high = None
    return {
        "n_control": n_c, "x_control": x_c, "rate_control": p_c,
        "n_treatment": n_t, "x_treatment": x_t, "rate_treatment": p_t,
        "diff": diff, "rel_lift": rel,
        "rel_ci_low": rel_low, "rel_ci_high": rel_high,
        "se_diff": se, "z": z, "p_value": float(2 * stats.norm.sf(abs(z))),
        "ci_low": diff - Z95 * se, "ci_high": diff + Z95 * se,
    }


def welch_from_sums(n_c, sum_c, sumsq_c, n_t, sum_t, sumsq_t):
    """Welch t-test from sufficient statistics (exact, no raw rows).
    Zero-variance arms give t=0/p=1 when means match; an impossible
    (negative) variance fails cleanly instead of a math domain error."""
    if n_c < 2 or n_t < 2:
        raise ValueError("Welch t-test needs n >= 2 per arm")
    m_c, m_t = sum_c / n_c, sum_t / n_t
    v_c = (sumsq_c - n_c * m_c ** 2) / (n_c - 1)
    v_t = (sumsq_t - n_t * m_t ** 2) / (n_t - 1)
    if v_c < -1e-6 or v_t < -1e-6:
        raise ValueError(
            "sums of squares imply a negative variance; the "
            "aggregates are inconsistent")
    v_c, v_t = max(v_c, 0.0), max(v_t, 0.0)
    se = math.sqrt(v_c / n_c + v_t / n_t)
    diff = m_t - m_c
    if se == 0:
        t, df, p_value, crit = 0.0, float(n_c + n_t - 2), \
            (1.0 if diff == 0 else 0.0), float(stats.t.ppf(0.975, n_c + n_t - 2))
    else:
        t = diff / se
        df = ((v_c / n_c + v_t / n_t) ** 2
              / ((v_c / n_c) ** 2 / (n_c - 1)
                 + (v_t / n_t) ** 2 / (n_t - 1)))
        crit = float(stats.t.ppf(0.975, df))
        p_value = float(2 * stats.t.sf(abs(t), df))
    return {
        "n_control": n_c, "mean_control": m_c, "sd_control": math.sqrt(v_c),
        "n_treatment": n_t, "mean_treatment": m_t,
        "sd_treatment": math.sqrt(v_t),
        "diff": diff, "rel_lift": diff / m_c if m_c else None,
        "se_diff": se, "t": t, "df": df, "p_value": p_value,
        "ci_low": diff - crit * se, "ci_high": diff + crit * se,
    }


def srm(n_c, n_t, planned_treatment_share=0.5):
    if n_c < 0 or n_t < 0 or n_c + n_t <= 0:
        raise ValueError("SRM needs assigned visitors > 0")
    if not 0 < planned_treatment_share < 1:
        raise ValueError("planned treatment share outside (0, 1)")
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


def decision_rule(srm_p, primary, guardrails, alpha=0.05):
    """The pre-registered ship rule, applied mechanically. Any one
    failure (broken assignment, weak/negative primary, guardrail
    breach) flips the decision to DO NOT SHIP."""
    rule = {
        "srm_p_above_0.001": bool(srm_p > 0.001),
        "primary_p_below_0.05": bool(primary["p_value"] < alpha),
        "primary_ci_excludes_zero": bool(primary["ci_low"] > 0),
        "guardrails_within_margins": bool(
            all(g["within_margin"] for g in guardrails.values())),
    }
    return rule, ("SHIP" if all(rule.values()) else "DO NOT SHIP")


def agg(rows, **match):
    sel = [r for r in rows if all(r[k] == v for k, v in match.items())]
    keys = ["assigned_visitors", "conversions", "revenue_pkr",
            "revenue_sumsq_pkr2", "refunded_orders", "page_errors",
            "latency_sum_ms", "latency_sumsq_ms2"]
    return {k: sum(r[k] for r in sel) for k in keys}


def peeking_simulation(days, n_per_arm_day, p, alpha=0.05,
                       sims=20000, seed=48):
    """Under a true null, how often does daily peeking at p<alpha
    produce at least one 'significant' day? Parameters come from
    the design (run length, expected traffic per arm, baseline),
    never typed constants. Vectorised increments."""
    if days <= 0 or n_per_arm_day <= 0 or not 0 < p < 1:
        raise ValueError("invalid peeking simulation parameters")
    rng = np.random.default_rng(seed)
    zcrit = float(stats.norm.ppf(1 - alpha / 2))
    hits_any = hits_final = done = 0
    while done < sims:
        batch = min(2000, sims - done)
        inc_c = rng.binomial(n_per_arm_day, p, (batch, days))
        inc_t = rng.binomial(n_per_arm_day, p, (batch, days))
        cum_c, cum_t = np.cumsum(inc_c, 1), np.cumsum(inc_t, 1)
        n = n_per_arm_day * np.arange(1, days + 1)
        p_c, p_t = cum_c / n, cum_t / n
        p_pool = (cum_c + cum_t) / (2 * n)
        with np.errstate(divide="ignore", invalid="ignore"):
            se = np.sqrt(p_pool * (1 - p_pool) * 2 / n)
            z = np.where(se > 0, np.abs(p_t - p_c) / np.where(se > 0, se, 1), 0)
        hits_any += int((z > zcrit).any(1).sum())
        hits_final += int((z[:, -1] > zcrit).sum())
        done += batch
    return {"sims": sims, "seed": seed, "days": days,
            "n_per_arm_day": n_per_arm_day, "baseline_p": p,
            "alpha": alpha,
            "false_positive_if_peek_daily": hits_any / sims,
            "false_positive_final_only": hits_final / sims,
            "bonferroni_alpha_per_look": alpha / days,
            "bonferroni_z_threshold": float(
                stats.norm.ppf(1 - alpha / days / 2))}


def _read_csv(filename):
    with open(RAW / filename, newline="", encoding="utf-8") as fh:
        return list(csv.DictReader(fh))


def main():
    try:
        manifest = json.loads((RAW / "data_manifest.json").read_text("utf-8"))
        design = manifest["main_experiment"]
        margins = manifest["guardrail_margins"]
        alpha = design["alpha_two_sided"]
        _check_design(design["design_baseline_rate"],
                      design["mde_relative"], alpha, design["power"])
        if not 0 < design["planned_treatment_share"] < 1:
            raise ValueError("planned_treatment_share outside (0, 1)")
        if design["expected_visitors_per_day"] <= 0:
            raise ValueError("expected_visitors_per_day must be > 0")
        for key in ("refund_rate_pp", "page_error_rate_pp",
                    "mean_latency_ms"):
            if margins[key] < 0:
                raise ValueError(f"guardrail margin {key} is negative")
        rows, _ = validate_daily(_read_csv("daily_segments_SAMPLE.csv"),
                                 design["id"])
        others, _ = validate_others(
            _read_csv("other_experiments_SAMPLE.csv"))
    except (OSError, ValueError, KeyError, TypeError) as exc:
        print(f"analysis failed: {exc}", file=sys.stderr)
        sys.exit(1)

    C, T = agg(rows, arm="control"), agg(rows, arm="treatment")
    primary = prop_test(C["assigned_visitors"], C["conversions"],
                        T["assigned_visitors"], T["conversions"])
    srm_main = srm(C["assigned_visitors"], T["assigned_visitors"],
                   design["planned_treatment_share"])
    rpv = welch_from_sums(C["assigned_visitors"], C["revenue_pkr"],
                          C["revenue_sumsq_pkr2"], T["assigned_visitors"],
                          T["revenue_pkr"], T["revenue_sumsq_pkr2"])
    aov = {"control": C["revenue_pkr"] / C["conversions"]
           if C["conversions"] else None,
           "treatment": T["revenue_pkr"] / T["conversions"]
           if T["conversions"] else None}
    aov["diff"] = (aov["treatment"] - aov["control"]
                   if aov["control"] is not None
                   and aov["treatment"] is not None else None)

    # Refund rate needs orders in both arms; with none it is
    # undefined and the guardrail cannot pass on evidence.
    if C["conversions"] > 0 and T["conversions"] > 0:
        refund = prop_test(C["conversions"], C["refunded_orders"],
                           T["conversions"], T["refunded_orders"])
    else:
        refund = {"n_control": C["conversions"],
                  "x_control": C["refunded_orders"], "rate_control": None,
                  "n_treatment": T["conversions"],
                  "x_treatment": T["refunded_orders"],
                  "rate_treatment": None, "diff": None, "rel_lift": None,
                  "rel_ci_low": None, "rel_ci_high": None,
                  "se_diff": None, "z": None, "p_value": None,
                  "ci_low": None, "ci_high": None}
    guardrails = {
        "refund_rate": refund,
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
        g["within_margin"] = bool(g["ci_high"] is not None
                                  and g["ci_high"] * 100 <= g["margin_pp"])
    g = guardrails["mean_latency_ms"]
    g["within_margin"] = bool(g["ci_high"] <= g["margin"])

    # Segments: device and customer type (pre-registered cuts).
    seg_defs = [("mobile", {"device": "mobile"}),
                ("desktop", {"device": "desktop"}),
                ("new", {"customer_type": "new"}),
                ("returning", {"customer_type": "returning"})]
    segments = []
    for name, match in seg_defs:
        c = agg(rows, arm="control", **match)
        t = agg(rows, arm="treatment", **match)
        if c["assigned_visitors"] <= 0 or t["assigned_visitors"] <= 0:
            print(f"analysis failed: segment {name} has no assigned "
                  f"visitors in one arm", file=sys.stderr)
            sys.exit(1)
        r = prop_test(c["assigned_visitors"], c["conversions"],
                      t["assigned_visitors"], t["conversions"])
        r["segment"] = name
        segments.append(r)
    adj = holm([s["p_value"] for s in segments])
    for s, a in zip(segments, adj):
        s["p_holm"] = a
        s["p_bonferroni"] = min(1.0, len(segments) * s["p_value"])
    # Interaction: is the mobile effect really bigger than desktop?
    mob, desk = segments[0], segments[1]
    int_diff = mob["diff"] - desk["diff"]
    int_se = math.sqrt(mob["se_diff"] ** 2 + desk["se_diff"] ** 2)
    int_z = int_diff / int_se if int_se > 0 else 0.0
    interaction = {"contrast": "mobile diff - desktop diff",
                   "diff": int_diff, "se": int_se, "z": int_z,
                   "p_value": float(2 * stats.norm.sf(abs(int_z)))}

    # Daily + cumulative (the peeking picture, on the SAMPLE data).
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
            "cum_rel_lift_pct": (cumr["rel_lift"] * 100
                                 if cumr["rel_lift"] is not None else None),
            "cum_z": cumr["z"], "cum_p": cumr["p_value"],
            "cum_ci_low_pp": cumr["ci_low"] * 100,
            "cum_ci_high_pp": cumr["ci_high"] * 100,
        })
    weekly = []
    for wk in range(math.ceil(len(dates) / 7)):
        wk_dates = set(dates[wk * 7:(wk + 1) * 7])
        sel = [r for r in rows if r["date"] in wk_dates]
        c, t = agg(sel, arm="control"), agg(sel, arm="treatment")
        r = prop_test(c["assigned_visitors"], c["conversions"],
                      t["assigned_visitors"], t["conversions"])
        r["week"] = wk + 1
        r["days"] = len(wk_dates)
        weekly.append(r)
    first_sig_day = next((i + 1 for i, d in enumerate(daily)
                          if d["cum_p"] < alpha), None)

    # Design arithmetic (alpha/power from the manifest throughout).
    n_req = sample_size(design["design_baseline_rate"],
                        design["mde_relative"], alpha, design["power"])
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
            min(C["assigned_visitors"], T["assigned_visitors"]), alpha),
        "power_curve": [
            {"rel_lift": lift,
             "power": power_at(design["design_baseline_rate"], lift,
                               n_req, alpha)}
            for lift in (0.02, 0.04, 0.06, 0.08, 0.10, 0.12, 0.15, 0.20)],
        "sensitivity_n_per_arm": {
            str(mde): sample_size(design["design_baseline_rate"], mde,
                                  alpha, design["power"])
            for mde in (0.05, 0.08, 0.10, 0.12, 0.15)},
    }

    # Other experiments: verdict computed, never typed. A failed SRM
    # means the effect is not interpretable at all.
    other_out = {}
    for exp in sorted({r["experiment_id"] for r in others}):
        c = next(r for r in others
                 if r["experiment_id"] == exp and r["arm"] == "control")
        t = next(r for r in others
                 if r["experiment_id"] == exp and r["arm"] == "treatment")
        entry = {
            "srm": srm(c["assigned_visitors"], t["assigned_visitors"],
                       c["planned_treatment_share"]),
            "primary": prop_test(c["assigned_visitors"], c["conversions"],
                                 t["assigned_visitors"], t["conversions"]),
            "note": c["note"],
        }
        base = entry["primary"]["rate_control"]
        if base and 0 < base < 1:
            entry["required_n_per_arm_mde10"] = sample_size(
                base, design["mde_relative"], alpha, design["power"])
            entry["achieved_power_mde10"] = power_at(
                base, design["mde_relative"],
                min(c["assigned_visitors"], t["assigned_visitors"]), alpha)
        else:
            entry["required_n_per_arm_mde10"] = None
            entry["achieved_power_mde10"] = None
        if entry["srm"]["p_value"] <= 0.001:
            entry["verdict"] = ("broken assignment (SRM) — effect not "
                                "interpretable; fix and rerun")
        elif entry["primary"]["p_value"] < alpha \
                and entry["primary"]["ci_low"] > 0:
            entry["verdict"] = "significant positive effect"
        elif entry["primary"]["p_value"] < alpha \
                and entry["primary"]["ci_high"] < 0:
            entry["verdict"] = "significant negative effect"
        else:
            entry["verdict"] = "inconclusive — CI straddles zero"
        other_out[exp] = entry

    rule, decision = decision_rule(srm_main["p_value"], primary,
                                   guardrails, alpha)
    peeking = peeking_simulation(
        days=len(dates),
        n_per_arm_day=max(1, round(design["expected_visitors_per_day"]
                                   * design["planned_treatment_share"])),
        p=design["design_baseline_rate"], alpha=alpha)

    summary = {
        "sample": bool(manifest.get("sample", False)),
        "business": manifest["business"],
        "experiment": design["id"],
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
        "peeking": peeking,
        "other_experiments": other_out,
        "decision_rule_checks": rule,
        "decision": decision,
    }
    OUT.mkdir(parents=True, exist_ok=True)
    (OUT / "experiment_summary.json").write_text(
        json.dumps(summary, indent=2) + "\n", encoding="utf-8")

    def pct(x):
        return round(x * 100, 4) if x is not None else ""

    def pfmt(p):
        # 6 significant figures: a tiny p stays tiny, never "0.0".
        return float(f"{p:.6g}") if p is not None else ""

    def num(x, dp=2):
        return round(x, dp) if x is not None else ""

    result_rows = [
        ["primary_conversion_rate_pct", pct(primary["rate_control"]),
         pct(primary["rate_treatment"]), pct(primary["diff"]),
         pct(primary["ci_low"]), pct(primary["ci_high"]),
         pfmt(primary["p_value"]), "two-proportion z"],
        ["revenue_per_visitor_pkr", num(rpv["mean_control"]),
         num(rpv["mean_treatment"]), num(rpv["diff"]),
         num(rpv["ci_low"]), num(rpv["ci_high"]),
         pfmt(rpv["p_value"]), "Welch t"],
        ["aov_pkr_descriptive", num(aov["control"]),
         num(aov["treatment"]), num(aov["diff"]),
         "", "", "", "descriptive only (post-treatment subset)"],
        ["guardrail_refund_rate_pct",
         pct(guardrails["refund_rate"]["rate_control"]),
         pct(guardrails["refund_rate"]["rate_treatment"]),
         pct(guardrails["refund_rate"]["diff"]),
         pct(guardrails["refund_rate"]["ci_low"]),
         pct(guardrails["refund_rate"]["ci_high"]),
         pfmt(guardrails["refund_rate"]["p_value"]),
         f"two-proportion z; margin +{margins['refund_rate_pp']}pp "
         f"on CI upper bound"],
        ["guardrail_page_error_rate_pct",
         pct(guardrails["page_error_rate"]["rate_control"]),
         pct(guardrails["page_error_rate"]["rate_treatment"]),
         pct(guardrails["page_error_rate"]["diff"]),
         pct(guardrails["page_error_rate"]["ci_low"]),
         pct(guardrails["page_error_rate"]["ci_high"]),
         pfmt(guardrails["page_error_rate"]["p_value"]),
         f"two-proportion z; margin +{margins['page_error_rate_pp']}pp "
         f"on CI upper bound"],
        ["guardrail_mean_latency_ms",
         num(guardrails["mean_latency_ms"]["mean_control"], 1),
         num(guardrails["mean_latency_ms"]["mean_treatment"], 1),
         num(guardrails["mean_latency_ms"]["diff"], 1),
         num(guardrails["mean_latency_ms"]["ci_low"], 1),
         num(guardrails["mean_latency_ms"]["ci_high"], 1),
         pfmt(guardrails["mean_latency_ms"]["p_value"]),
         f"Welch t; margin +{margins['mean_latency_ms']}ms "
         f"on CI upper bound"],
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
                        pct(s["diff"]),
                        round(s["rel_lift"] * 100, 2)
                        if s["rel_lift"] is not None else "",
                        pct(s["ci_low"]), pct(s["ci_high"]),
                        pfmt(s["p_value"]), pfmt(s["p_holm"]),
                        pfmt(s["p_bonferroni"])])

    with open(OUT / "daily_SAMPLE.csv", "w", newline="",
              encoding="utf-8") as fh:
        w = csv.DictWriter(fh, fieldnames=list(daily[0].keys()))
        w.writeheader()
        for d in daily:
            w.writerow({k: (round(v, 6) if isinstance(v, float) else v)
                        for k, v in d.items()})

    rel = (f"{primary['rel_lift']:+.1%}" if primary["rel_lift"] is not None
           else "rel lift undefined (zero control rate)")
    print(f"EXP-01: n={C['assigned_visitors']:,}/{T['assigned_visitors']:,} "
          f"conv {primary['rate_control']:.2%} -> "
          f"{primary['rate_treatment']:.2%} "
          f"({rel} rel, p={primary['p_value']:.4f}); "
          f"SRM p={srm_main['p_value']:.3f}; decision={decision}")


if __name__ == "__main__":
    main()
