#!/usr/bin/env python3
"""P48 verification suite: independent recomputation.

Headlines are recomputed from the raw CSVs with plain Python, then
cross-checked three ways: scipy (chi2_contingency, ttest_ind_from_
stats, chisquare), statsmodels (proportions_ztest, NormalIndPower),
and the stdlib NormalDist for the sample-size formula. The summary
JSON, exported CSVs, SQLite views, LibreOffice-recalculated workbook
formulas, PDF and README numbers must all agree. A check that cannot
run (e.g. no recalc copy) fails loudly.

Run: python3 src/checks.py
"""
import csv
import json
import math
import re
import sqlite3
import subprocess
import sys
from pathlib import Path
from statistics import NormalDist

from scipy import stats

ROOT = Path(__file__).resolve().parents[1]
RAW, OUT = ROOT / "data" / "raw", ROOT / "outputs"
passed = failed = 0
failures = []


def check(name, cond, detail=""):
    global passed, failed
    if cond:
        passed += 1
    else:
        failed += 1
        failures.append(f"{name} {detail}".strip())
        print(f"FAIL: {name} {detail}")


def eq(name, got, want, tol=0):
    if isinstance(got, (int, float)) and isinstance(want, (int, float)):
        ok = abs(got - want) <= tol
    else:
        ok = got == want
    check(name, ok, f"got {got!r} want {want!r}")


def load(path):
    with open(path, newline="", encoding="utf-8") as fh:
        return list(csv.DictReader(fh))


def main():
    S = json.loads((OUT / "experiment_summary.json").read_text("utf-8"))
    rows = load(RAW / "daily_segments_SAMPLE.csv")
    others = load(RAW / "other_experiments_SAMPLE.csv")
    manifest = json.loads((RAW / "data_manifest.json").read_text("utf-8"))

    # ---- raw data shape and integrity ----
    eq("daily rows = 35d x 2 arms x 2 devices x 2 customer types",
       len(rows), 280)
    eq("distinct dates", len({r["date"] for r in rows}), 35)
    check("all rows EXP-01", all(r["experiment_id"] == "EXP-01-checkout"
                                 for r in rows))
    check("conversions <= assigned, refunds <= conversions",
          all(int(r["conversions"]) <= int(r["assigned_visitors"]) and
              int(r["refunded_orders"]) <= int(r["conversions"])
              for r in rows))
    check("revenue zero iff no conversions",
          all((int(r["revenue_pkr"]) == 0) == (int(r["conversions"]) == 0)
              for r in rows))
    check("manifest labelled SAMPLE", manifest["sample"] is True)
    check("summary labelled SAMPLE", S["sample"] is True)

    def agg(**match):
        sel = [r for r in rows if all(r[k] == v for k, v in match.items())]
        keys = ["assigned_visitors", "conversions", "revenue_pkr",
                "revenue_sumsq_pkr2", "refunded_orders", "page_errors",
                "latency_sum_ms", "latency_sumsq_ms2"]
        return {k: sum(int(r[k]) for r in sel) for k in keys}

    C, T = agg(arm="control"), agg(arm="treatment")
    P = S["primary_conversion"]

    # ---- primary, recomputed plainly + scipy/statsmodels cross-check ----
    eq("n control", P["n_control"], C["assigned_visitors"])
    eq("n treatment", P["n_treatment"], T["assigned_visitors"])
    eq("conversions control", P["x_control"], C["conversions"])
    eq("conversions treatment", P["x_treatment"], T["conversions"])
    p_c = C["conversions"] / C["assigned_visitors"]
    p_t = T["conversions"] / T["assigned_visitors"]
    eq("rate control", P["rate_control"], p_c, 1e-12)
    eq("rate treatment", P["rate_treatment"], p_t, 1e-12)
    eq("diff", P["diff"], p_t - p_c, 1e-12)
    eq("rel lift", P["rel_lift"], (p_t - p_c) / p_c, 1e-12)
    chi2, p_chi, _, _ = stats.chi2_contingency(
        [[C["conversions"], C["assigned_visitors"] - C["conversions"]],
         [T["conversions"], T["assigned_visitors"] - T["conversions"]]],
        correction=False)
    eq("z^2 = chi2 (scipy)", P["z"] ** 2, chi2, 1e-9)
    eq("p = chi2 p (scipy)", P["p_value"], p_chi, 1e-9)
    try:
        from statsmodels.stats.proportion import proportions_ztest
        z_sm, p_sm = proportions_ztest(
            [T["conversions"], C["conversions"]],
            [T["assigned_visitors"], C["assigned_visitors"]])
        eq("z = statsmodels proportions_ztest", P["z"], float(z_sm), 1e-9)
        eq("p = statsmodels proportions_ztest", P["p_value"],
           float(p_sm), 1e-9)
    except ImportError:
        check("statsmodels available for cross-check", False)
    se_u = math.sqrt(p_c * (1 - p_c) / C["assigned_visitors"]
                     + p_t * (1 - p_t) / T["assigned_visitors"])
    z95 = NormalDist().inv_cdf(0.975)
    eq("CI low (stdlib z)", P["ci_low"], (p_t - p_c) - z95 * se_u, 1e-9)
    eq("CI high (stdlib z)", P["ci_high"], (p_t - p_c) + z95 * se_u, 1e-9)
    check("primary significant, CI excludes zero",
          P["p_value"] < 0.05 and P["ci_low"] > 0)

    # ---- SRM ----
    srm_chi2, srm_p = stats.chisquare(
        [C["assigned_visitors"], T["assigned_visitors"]])
    eq("SRM chi2 (scipy chisquare)", S["srm"]["chi2"], float(srm_chi2), 1e-9)
    eq("SRM p (scipy chisquare)", S["srm"]["p_value"], float(srm_p), 1e-9)
    check("SRM passes p>0.001", S["srm"]["p_value"] > 0.001)

    # ---- revenue per visitor: Welch via scipy from sufficient stats ----
    def mean_sd(n, s, sq):
        m = s / n
        return m, math.sqrt((sq - n * m * m) / (n - 1))
    m_c, sd_c = mean_sd(C["assigned_visitors"], C["revenue_pkr"],
                        C["revenue_sumsq_pkr2"])
    m_t, sd_t = mean_sd(T["assigned_visitors"], T["revenue_pkr"],
                        T["revenue_sumsq_pkr2"])
    R = S["revenue_per_visitor"]
    eq("RPV control", R["mean_control"], m_c, 1e-9)
    eq("RPV treatment", R["mean_treatment"], m_t, 1e-9)
    t_sp, p_sp = stats.ttest_ind_from_stats(
        m_t, sd_t, T["assigned_visitors"],
        m_c, sd_c, C["assigned_visitors"], equal_var=False)
    eq("RPV t (scipy)", R["t"], float(t_sp), 1e-9)
    eq("RPV p (scipy)", R["p_value"], float(p_sp), 1e-9)
    eq("AOV control", S["aov_pkr"]["control"],
       C["revenue_pkr"] / C["conversions"], 1e-9)
    eq("AOV treatment", S["aov_pkr"]["treatment"],
       T["revenue_pkr"] / T["conversions"], 1e-9)

    # ---- guardrails ----
    G = S["guardrails"]
    eq("refund rate control", G["refund_rate"]["rate_control"],
       C["refunded_orders"] / C["conversions"], 1e-12)
    eq("page error rate treatment", G["page_error_rate"]["rate_treatment"],
       T["page_errors"] / T["assigned_visitors"], 1e-12)
    lm_c, lsd_c = mean_sd(C["assigned_visitors"], C["latency_sum_ms"],
                          C["latency_sumsq_ms2"])
    lm_t, lsd_t = mean_sd(T["assigned_visitors"], T["latency_sum_ms"],
                          T["latency_sumsq_ms2"])
    eq("latency mean control", G["mean_latency_ms"]["mean_control"],
       lm_c, 1e-9)
    lt, lp = stats.ttest_ind_from_stats(
        lm_t, lsd_t, T["assigned_visitors"],
        lm_c, lsd_c, C["assigned_visitors"], equal_var=False)
    eq("latency t (scipy)", G["mean_latency_ms"]["t"], float(lt), 1e-9)
    check("all guardrails within margins",
          all(g["within_margin"] for g in G.values()))
    check("refund CI upper inside +1.5pp",
          G["refund_rate"]["ci_high"] * 100 <= 1.5)
    check("error CI upper inside +0.5pp",
          G["page_error_rate"]["ci_high"] * 100 <= 0.5)
    check("latency CI upper inside +200ms",
          G["mean_latency_ms"]["ci_high"] <= 200)

    # ---- segments: partition, Holm recomputed by hand ----
    segs = {s["segment"]: s for s in S["segments"]}
    eq("segment count", len(segs), 4)
    for a, b in (("mobile", "desktop"), ("new", "returning")):
        eq(f"{a}+{b} n control = overall",
           segs[a]["n_control"] + segs[b]["n_control"], P["n_control"])
        eq(f"{a}+{b} conversions treatment = overall",
           segs[a]["x_treatment"] + segs[b]["x_treatment"],
           P["x_treatment"])
    for name, match in (("mobile", {"device": "mobile"}),
                        ("desktop", {"device": "desktop"}),
                        ("new", {"customer_type": "new"}),
                        ("returning", {"customer_type": "returning"})):
        c, t = agg(arm="control", **match), agg(arm="treatment", **match)
        eq(f"{name} n control", segs[name]["n_control"],
           c["assigned_visitors"])
        eq(f"{name} rate treatment", segs[name]["rate_treatment"],
           t["conversions"] / t["assigned_visitors"], 1e-12)
    raw_ps = sorted((s["p_value"], s["segment"]) for s in S["segments"])
    running = 0.0
    for rank, (p, name) in enumerate(raw_ps):
        running = max(running, (4 - rank) * p)
        eq(f"Holm p {name}", segs[name]["p_holm"], min(1.0, running), 1e-12)
    check("only mobile Holm-significant",
          [s["segment"] for s in S["segments"] if s["p_holm"] < 0.05]
          == ["mobile"])
    check("new raw-significant but not Holm (the trap)",
          segs["new"]["p_value"] < 0.05 < segs["new"]["p_holm"])
    inter = S["interaction_device"]
    eq("interaction diff", inter["diff"],
       segs["mobile"]["diff"] - segs["desktop"]["diff"], 1e-12)
    check("interaction not significant (p>0.05)", inter["p_value"] > 0.05)

    # ---- design arithmetic, stdlib NormalDist + statsmodels power ----
    nd = NormalDist()
    p1, mde = 0.048, 0.10
    p2, pbar = p1 * (1 + mde), (p1 + p1 * (1 + mde)) / 2
    n_formula = math.ceil(
        (nd.inv_cdf(0.975) * math.sqrt(2 * pbar * (1 - pbar))
         + nd.inv_cdf(0.80) * math.sqrt(p1 * (1 - p1) + p2 * (1 - p2))) ** 2
        / (p2 - p1) ** 2)
    eq("required n/arm (stdlib formula)", S["design"]["required_n_per_arm"],
       n_formula)
    eq("required total", S["design"]["required_total"], 2 * n_formula)
    check("actual n exceeds required",
          S["design"]["actual_n_per_arm_min"] >= n_formula)
    check("power at MDE/actual n in [0.80, 0.90]",
          0.80 <= S["design"]["power_at_mde_actual_n"] <= 0.90)
    curve = S["design"]["power_curve"]
    check("power curve monotone", all(
        curve[i]["power"] < curve[i + 1]["power"]
        for i in range(len(curve) - 1)))
    eq("power at MDE/planned n ~0.80",
       next(c["power"] for c in curve if c["rel_lift"] == 0.10), 0.80, 0.005)
    sens = S["design"]["sensitivity_n_per_arm"]
    check("sensitivity: smaller MDE needs larger n",
          sens["0.05"] > sens["0.08"] > sens["0.1"] > sens["0.12"]
          > sens["0.15"])
    try:
        from statsmodels.stats.power import NormalIndPower
        from statsmodels.stats.proportion import proportion_effectsize
        es = proportion_effectsize(p2, p1)
        pw = NormalIndPower().power(es, nobs1=n_formula, alpha=0.05)
        check("statsmodels power at required n in [0.78, 0.82]",
              0.78 <= pw <= 0.82, f"got {pw}")
    except ImportError:
        check("statsmodels power available", False)

    # ---- daily / weekly / peeking ----
    daily = load(OUT / "daily_SAMPLE.csv")
    eq("daily rows", len(daily), 35)
    eq("daily n control sums to overall",
       sum(int(d["n_control"]) for d in daily), P["n_control"])
    eq("final cumulative diff = primary diff",
       float(daily[-1]["cum_diff_pp"]), P["diff"] * 100, 1e-4)
    eq("final cumulative p = primary p",
       float(daily[-1]["cum_p"]), P["p_value"], 1e-5)
    first_sig = next(i + 1 for i, d in enumerate(daily)
                     if float(d["cum_p"]) < 0.05)
    eq("first cumulative significant day",
       S["first_cumulative_significant_day"], first_sig)
    check("day-14 cumulative lift overstates final",
          float(daily[13]["cum_rel_lift_pct"])
          > float(daily[-1]["cum_rel_lift_pct"]) + 5)
    eq("weekly rows", len(S["weekly"]), 5)
    eq("weekly n control sums to overall",
       sum(w["n_control"] for w in S["weekly"]), P["n_control"])
    pk = S["peeking"]
    eq("peeking days = run length", pk["days"], 35)
    eq("peeking n/arm/day from design traffic",
       pk["n_per_arm_day"], round(2050 * 0.5))
    eq("peeking baseline = design baseline", pk["baseline_p"], 0.048)
    eq("peeking sims", pk["sims"], 20000)
    eq("peeking seed", pk["seed"], 48)
    check("peeking false-positive rate in [0.20, 0.35]",
          0.20 <= pk["false_positive_if_peek_daily"] <= 0.35,
          f"got {pk['false_positive_if_peek_daily']}")
    check("fixed-look false-positive rate ~0.05",
          0.04 <= pk["false_positive_final_only"] <= 0.06)
    eq("Bonferroni alpha per look", pk["bonferroni_alpha_per_look"],
       0.05 / 35, 1e-12)
    eq("Bonferroni z threshold", pk["bonferroni_z_threshold"],
       nd.inv_cdf(1 - 0.05 / 35 / 2), 1e-9)

    # ---- other experiments ----
    eq("other experiment rows", len(others), 4)
    broken = S["other_experiments"]["EXP-02-banner-BROKEN"]
    eq("EXP-02 SRM chi2 = 38.4 by hand", broken["srm"]["chi2"], 38.4, 1e-9)
    check("EXP-02 SRM fails p<0.001", broken["srm"]["p_value"] < 0.001)
    under = S["other_experiments"]["EXP-03-shipping-threshold"]
    check("EXP-03 CI straddles zero (inconclusive)",
          under["primary"]["ci_low"] < 0 < under["primary"]["ci_high"])
    check("EXP-03 power for MDE < 15%",
          under["achieved_power_mde10"] < 0.15)
    check("EXP-03 required n >> actual n",
          under["required_n_per_arm_mde10"] > 10 * 1850)

    # ---- decision rule ----
    check("decision rule all pass",
          all(S["decision_rule_checks"].values()))
    eq("decision", S["decision"], "SHIP")


    # ---- every remaining summary field recomputed plainly ----
    def prop_re(nc, xc, nt, xt):
        pc, pt = xc / nc, xt / nt
        d = pt - pc
        pp_ = (xc + xt) / (nc + nt)
        sep = math.sqrt(pp_ * (1 - pp_) * (1 / nc + 1 / nt))
        se = math.sqrt(pc * (1 - pc) / nc + pt * (1 - pt) / nt)
        z = d / sep if sep else 0.0
        out = {"rate_control": pc, "rate_treatment": pt, "diff": d,
               "se_diff": se, "z": z,
               "p_value": 2 * stats.norm.sf(abs(z)),
               "ci_low": d - z95 * se, "ci_high": d + z95 * se,
               "rel_lift": d / pc if pc else None}
        if xc and xt:
            sel = math.sqrt((1 - pc) / xc + (1 - pt) / xt)
            out["rel_ci_low"] = math.exp(math.log(pt / pc) - z95 * sel) - 1
            out["rel_ci_high"] = math.exp(math.log(pt / pc) + z95 * sel) - 1
        return out

    def welch_re(nc, sc, sqc, nt, st, sqt):
        mc, sd_c_ = mean_sd(nc, sc, sqc)
        mt, sd_t_ = mean_sd(nt, st, sqt)
        vc, vt = sd_c_ ** 2, sd_t_ ** 2
        se = math.sqrt(vc / nc + vt / nt)
        df = ((vc / nc + vt / nt) ** 2
              / ((vc / nc) ** 2 / (nc - 1) + (vt / nt) ** 2 / (nt - 1)))
        crit = float(stats.t.ppf(0.975, df))
        return {"mean_control": mc, "mean_treatment": mt,
                "sd_control": sd_c_, "sd_treatment": sd_t_,
                "diff": mt - mc, "se_diff": se, "df": df,
                "t": (mt - mc) / se,
                "p_value": float(2 * stats.t.sf(abs((mt - mc) / se), df)),
                "ci_low": mt - mc - crit * se,
                "ci_high": mt - mc + crit * se,
                "rel_lift": (mt - mc) / mc}

    def compare(name, got, want, tol=1e-9):
        for k, v in want.items():
            if isinstance(v, float):
                eq(f"{name}.{k}", got[k], v, tol)
            else:
                eq(f"{name}.{k}", got[k], v)

    compare("primary", P, prop_re(C["assigned_visitors"],
            C["conversions"], T["assigned_visitors"], T["conversions"]))
    compare("rpv", R, welch_re(C["assigned_visitors"], C["revenue_pkr"],
            C["revenue_sumsq_pkr2"], T["assigned_visitors"],
            T["revenue_pkr"], T["revenue_sumsq_pkr2"]), 1e-7)
    eq("aov diff", S["aov_pkr"]["diff"],
       T["revenue_pkr"] / T["conversions"]
       - C["revenue_pkr"] / C["conversions"], 1e-9)
    compare("guardrail refund", G["refund_rate"],
            prop_re(C["conversions"], C["refunded_orders"],
                    T["conversions"], T["refunded_orders"]))
    compare("guardrail errors", G["page_error_rate"],
            prop_re(C["assigned_visitors"], C["page_errors"],
                    T["assigned_visitors"], T["page_errors"]))
    compare("guardrail latency", G["mean_latency_ms"],
            welch_re(C["assigned_visitors"], C["latency_sum_ms"],
                     C["latency_sumsq_ms2"], T["assigned_visitors"],
                     T["latency_sum_ms"], T["latency_sumsq_ms2"]), 1e-7)
    eq("refund margin from manifest", G["refund_rate"]["margin_pp"],
       manifest["guardrail_margins"]["refund_rate_pp"])
    eq("error margin from manifest", G["page_error_rate"]["margin_pp"],
       manifest["guardrail_margins"]["page_error_rate_pp"])
    eq("latency margin from manifest", G["mean_latency_ms"]["margin"],
       manifest["guardrail_margins"]["mean_latency_ms"])
    for name, match in (("mobile", {"device": "mobile"}),
                        ("desktop", {"device": "desktop"}),
                        ("new", {"customer_type": "new"}),
                        ("returning", {"customer_type": "returning"})):
        c, t = agg(arm="control", **match), agg(arm="treatment", **match)
        compare(f"segment {name}", segs[name],
                prop_re(c["assigned_visitors"], c["conversions"],
                        t["assigned_visitors"], t["conversions"]))
        eq(f"segment {name} bonferroni", segs[name]["p_bonferroni"],
           min(1.0, 4 * segs[name]["p_value"]), 1e-12)
    int_se = math.sqrt(segs["mobile"]["se_diff"] ** 2
                       + segs["desktop"]["se_diff"] ** 2)
    eq("interaction se", inter["se"], int_se, 1e-12)
    eq("interaction z", inter["z"], inter["diff"] / int_se, 1e-9)
    eq("interaction p", inter["p_value"],
       float(2 * stats.norm.sf(abs(inter["diff"] / int_se))), 1e-12)
    eq("srm observed share", S["srm"]["observed_treatment_share"],
       T["assigned_visitors"]
       / (C["assigned_visitors"] + T["assigned_visitors"]), 1e-12)
    eq("srm planned share", S["srm"]["planned_treatment_share"],
       manifest["main_experiment"]["planned_treatment_share"])
    eq("period start", S["period"]["start"], "2026-10-05")
    eq("period end", S["period"]["end"], "2026-11-08")
    eq("period days", S["period"]["days"], 35)
    eq("business from manifest", S["business"], manifest["business"])
    eq("experiment id", S["experiment"],
       manifest["main_experiment"]["id"])
    # design: sensitivity + curve exact (two-sided power, both tails)
    def power_re(p1_, lift, n_):
        p2_ = p1_ * (1 + lift)
        pb_ = (p1_ + p2_) / 2
        za_ = nd.inv_cdf(0.975)
        se0 = math.sqrt(2 * pb_ * (1 - pb_) / n_)
        se1 = math.sqrt((p1_ * (1 - p1_) + p2_ * (1 - p2_)) / n_)
        return (nd.cdf(((p2_ - p1_) - za_ * se0) / se1)
                + nd.cdf((-(p2_ - p1_) - za_ * se0) / se1))
    for mde_s, n_want in sens.items():
        mde_f = float(mde_s)
        p2_ = p1 * (1 + mde_f)
        pb_ = (p1 + p2_) / 2
        n_form = math.ceil(
            (nd.inv_cdf(0.975) * math.sqrt(2 * pb_ * (1 - pb_))
             + nd.inv_cdf(0.80)
             * math.sqrt(p1 * (1 - p1) + p2_ * (1 - p2_))) ** 2
            / (p2_ - p1) ** 2)
        eq(f"sensitivity n MDE {mde_s}", n_want, n_form)
    for c in curve:
        eq(f"power curve lift {c['rel_lift']}", c["power"],
           power_re(p1, c["rel_lift"], n_formula), 1e-9)
    eq("planned days", S["design"]["planned_days_at_expected_traffic"],
       math.ceil(2 * n_formula / 2050))
    eq("actual days", S["design"]["actual_days"], 35)
    eq("power at MDE actual n exact",
       S["design"]["power_at_mde_actual_n"],
       power_re(p1, 0.10, min(C["assigned_visitors"],
                              T["assigned_visitors"])), 1e-9)
    # weekly every field
    dates_sorted = sorted({r["date"] for r in rows})
    for wk in range(5):
        sel = [r for r in rows
               if r["date"] in set(dates_sorted[wk * 7:(wk + 1) * 7])]
        nc = sum(int(r["assigned_visitors"]) for r in sel
                 if r["arm"] == "control")
        xc = sum(int(r["conversions"]) for r in sel
                 if r["arm"] == "control")
        nt = sum(int(r["assigned_visitors"]) for r in sel
                 if r["arm"] == "treatment")
        xt = sum(int(r["conversions"]) for r in sel
                 if r["arm"] == "treatment")
        compare(f"weekly {wk + 1}", S["weekly"][wk],
                prop_re(nc, xc, nt, xt))
        eq(f"weekly {wk + 1} days", S["weekly"][wk]["days"], 7)
    # other experiments every field + verdicts
    for exp, entry in S["other_experiments"].items():
        c = next(r for r in others if r["experiment_id"] == exp
                 and r["arm"] == "control")
        t = next(r for r in others if r["experiment_id"] == exp
                 and r["arm"] == "treatment")
        compare(f"{exp} primary", entry["primary"],
                prop_re(int(c["assigned_visitors"]),
                        int(c["conversions"]),
                        int(t["assigned_visitors"]),
                        int(t["conversions"])))
        chi2_o, p_o = stats.chisquare(
            [int(c["assigned_visitors"]), int(t["assigned_visitors"])])
        eq(f"{exp} srm chi2", entry["srm"]["chi2"], float(chi2_o), 1e-9)
        eq(f"{exp} srm p", entry["srm"]["p_value"], float(p_o), 1e-12)
        base = int(c["conversions"]) / int(c["assigned_visitors"])
        p2_ = base * 1.10
        pb_ = (base + p2_) / 2
        eq(f"{exp} required n", entry["required_n_per_arm_mde10"],
           math.ceil((nd.inv_cdf(0.975)
                      * math.sqrt(2 * pb_ * (1 - pb_))
                      + nd.inv_cdf(0.80)
                      * math.sqrt(base * (1 - base)
                                  + p2_ * (1 - p2_))) ** 2
                     / (p2_ - base) ** 2))
        eq(f"{exp} achieved power", entry["achieved_power_mde10"],
           power_re(base, 0.10, min(int(c["assigned_visitors"]),
                                    int(t["assigned_visitors"]))), 1e-9)
    check("EXP-02 verdict broken",
          "broken" in broken["verdict"])
    check("EXP-03 verdict inconclusive",
          "inconclusive" in under["verdict"])
    # decision rule derived, not typed
    eq("rule srm", S["decision_rule_checks"]["srm_p_above_0.001"],
       S["srm"]["p_value"] > 0.001)
    eq("rule primary p", S["decision_rule_checks"]["primary_p_below_0.05"],
       P["p_value"] < 0.05)
    eq("rule ci", S["decision_rule_checks"]["primary_ci_excludes_zero"],
       P["ci_low"] > 0)
    eq("rule guardrails",
       S["decision_rule_checks"]["guardrails_within_margins"],
       all(g["within_margin"] for g in G.values()))

    # ---- unit regressions: degenerate + variant behaviour ----
    sys.path.insert(0, str(ROOT / "src"))
    import analysis as _an
    import validate as _val
    z_both = _an.prop_test(1000, 0, 1000, 0)
    check("zero conversions both arms: diff 0 p 1",
          z_both["diff"] == 0 and z_both["p_value"] == 1.0
          and z_both["rel_lift"] is None)
    z_ctrl = _an.prop_test(1000, 0, 1000, 50)
    check("zero control conversions: rel lift undefined, no crash",
          z_ctrl["rel_lift"] is None and z_ctrl["diff"] == 0.05)
    w_zero = _an.welch_from_sums(100, 0, 0, 100, 0, 0)
    check("zero-variance Welch: t 0 p 1",
          w_zero["t"] == 0.0 and w_zero["p_value"] == 1.0)
    eq("power includes lower tail (2% lift)",
       _an.power_at(0.048, 0.02, 32607), power_re(0.048, 0.02, 32607),
       1e-12)
    _rule, _dec = _an.decision_rule(
        0.5, {"p_value": 0.001, "ci_low": -0.01},
        {"g": {"within_margin": True}})
    eq("decision flips when treatment loses", _dec, "DO NOT SHIP")
    _rule, _dec = _an.decision_rule(
        0.0001, {"p_value": 0.001, "ci_low": 0.01},
        {"g": {"within_margin": True}})
    eq("decision flips on SRM failure", _dec, "DO NOT SHIP")
    _rule, _dec = _an.decision_rule(
        0.5, {"p_value": 0.001, "ci_low": 0.01},
        {"g": {"within_margin": False}})
    eq("decision flips on guardrail breach", _dec, "DO NOT SHIP")

    def rejects(name, mutate):
        trial = [dict(r) for r in rows]
        mutate(trial)
        try:
            _val.validate_daily(trial, "EXP-01-checkout")
            check(name, False, "accepted bad input")
        except ValueError:
            check(name, True)
    rejects("validator rejects unknown device (tablet)",
            lambda t: t[0].update(device="tablet"))
    rejects("validator rejects other experiment mixed in",
            lambda t: t[0].update(experiment_id="EXP-99"))
    rejects("validator rejects float count",
            lambda t: t[0].update(assigned_visitors="361.5"))
    rejects("validator rejects page_errors > assigned",
            lambda t: t[0].update(page_errors="99999"))
    rejects("validator rejects impossible revenue sumsq",
            lambda t: t[0].update(revenue_sumsq_pkr2="1"))
    rejects("validator rejects wrong weekday",
            lambda t: t[0].update(weekday="Fri"))
    rejects("validator rejects conflicting duplicate",
            lambda t: t.append({**t[0], "conversions": "99"}))
    _clean, _absorbed = _val.validate_daily(
        [dict(r) for r in rows] + [dict(rows[0])], "EXP-01-checkout")
    eq("identical duplicate absorbed", _absorbed, 1)
    eq("absorbed duplicate keeps row count", len(_clean), 280)

    # ---- exported CSVs agree with summary ----
    results = {r["metric"]: r for r in load(OUT / "results_SAMPLE.csv")}
    eq("results CSV primary diff pp",
       float(results["primary_conversion_rate_pct"]["diff_t_minus_c"]),
       P["diff"] * 100, 1e-3)
    eq("results CSV RPV diff",
       float(results["revenue_per_visitor_pkr"]["diff_t_minus_c"]),
       R["diff"], 0.01)
    seg_csv = {r["segment"]: r for r in load(OUT / "segments_SAMPLE.csv")}
    eq("segments CSV mobile Holm p",
       float(seg_csv["mobile"]["p_holm"]), segs["mobile"]["p_holm"], 1e-5)
    for name, srow in seg_csv.items():
        seg = segs[name]
        eq(f"segments CSV {name} n control",
           int(srow["n_control"]), seg["n_control"])
        eq(f"segments CSV {name} diff pp",
           float(srow["diff_pp"]), seg["diff"] * 100, 1e-3)
        eq(f"segments CSV {name} rel lift",
           float(srow["rel_lift_pct"]), seg["rel_lift"] * 100, 0.01)
        eq(f"segments CSV {name} p raw",
           float(srow["p_raw"]), seg["p_value"], 1e-5)
        eq(f"segments CSV {name} p holm",
           float(srow["p_holm"]), seg["p_holm"], 1e-5)
        eq(f"segments CSV {name} p bonferroni",
           float(srow["p_bonferroni"]), seg["p_bonferroni"], 1e-5)
    exp_results = {
        "primary_conversion_rate_pct": (P["rate_control"] * 100,
            P["rate_treatment"] * 100, P["diff"] * 100,
            P["ci_low"] * 100, P["ci_high"] * 100, P["p_value"]),
        "revenue_per_visitor_pkr": (R["mean_control"], R["mean_treatment"],
            R["diff"], R["ci_low"], R["ci_high"], R["p_value"]),
        "guardrail_refund_rate_pct": (
            G["refund_rate"]["rate_control"] * 100,
            G["refund_rate"]["rate_treatment"] * 100,
            G["refund_rate"]["diff"] * 100,
            G["refund_rate"]["ci_low"] * 100,
            G["refund_rate"]["ci_high"] * 100,
            G["refund_rate"]["p_value"]),
        "guardrail_page_error_rate_pct": (
            G["page_error_rate"]["rate_control"] * 100,
            G["page_error_rate"]["rate_treatment"] * 100,
            G["page_error_rate"]["diff"] * 100,
            G["page_error_rate"]["ci_low"] * 100,
            G["page_error_rate"]["ci_high"] * 100,
            G["page_error_rate"]["p_value"]),
        "guardrail_mean_latency_ms": (
            G["mean_latency_ms"]["mean_control"],
            G["mean_latency_ms"]["mean_treatment"],
            G["mean_latency_ms"]["diff"], G["mean_latency_ms"]["ci_low"],
            G["mean_latency_ms"]["ci_high"],
            G["mean_latency_ms"]["p_value"]),
    }
    for metric, vals in exp_results.items():
        row = results[metric]
        for col, want in zip(("control", "treatment", "diff_t_minus_c",
                              "ci95_low", "ci95_high", "p_value"), vals):
            got = float(row[col])
            tol = max(0.06, abs(want) * 1e-4) if col != "p_value" \
                else max(1e-9, abs(want) * 1e-4)
            eq(f"results CSV {metric} {col}", got, want, tol)
    check("results CSV latency p is not rounded to 0.0",
          float(results["guardrail_mean_latency_ms"]["p_value"]) > 0)
    # daily CSV cellwise vs cumulative recompute
    cum_nc = cum_xc = cum_nt = cum_xt = 0
    for i, drow in enumerate(daily):
        day_rows = [r for r in rows if r["date"] == drow["date"]]
        nc = sum(int(r["assigned_visitors"]) for r in day_rows
                 if r["arm"] == "control")
        xc = sum(int(r["conversions"]) for r in day_rows
                 if r["arm"] == "control")
        nt = sum(int(r["assigned_visitors"]) for r in day_rows
                 if r["arm"] == "treatment")
        xt = sum(int(r["conversions"]) for r in day_rows
                 if r["arm"] == "treatment")
        cum_nc += nc; cum_xc += xc; cum_nt += nt; cum_xt += xt
        cr = prop_re(cum_nc, cum_xc, cum_nt, cum_xt)
        eq(f"daily CSV day {i + 1} n control",
           int(drow["n_control"]), nc)
        eq(f"daily CSV day {i + 1} cum diff",
           float(drow["cum_diff_pp"]), cr["diff"] * 100, 1e-4)
        eq(f"daily CSV day {i + 1} cum rel lift",
           float(drow["cum_rel_lift_pct"]), cr["rel_lift"] * 100, 1e-3)
        eq(f"daily CSV day {i + 1} cum p",
           float(drow["cum_p"]), cr["p_value"], 1e-5)

    # ---- SQLite views agree with CSV aggregates ----
    db = ROOT / "data" / "processed" / "experiments.db"
    check("database built", db.exists())
    if db.exists():
        conn = sqlite3.connect(db)
        view = dict(conn.execute(
            "SELECT arm, assigned FROM v_arm_totals").fetchall())
        eq("DB view n control", view.get("control"), C["assigned_visitors"])
        eq("DB view n treatment", view.get("treatment"),
           T["assigned_visitors"])
        n_daily = conn.execute(
            "SELECT COUNT(*) FROM v_daily_totals").fetchone()[0]
        eq("DB daily view rows = 35d x 2 arms", n_daily, 70)
        seg_view = conn.execute(
            "SELECT SUM(assigned) FROM v_segment_totals").fetchone()[0]
        eq("DB segment view total assigned", seg_view,
           C["assigned_visitors"] + T["assigned_visitors"])
        # every analysis query executes and query 1/7/8 agree
        sql_text = (ROOT / "sql" / "analysis_queries.sql").read_text("utf-8")
        sql_code = "\n".join(
            line for line in sql_text.splitlines()
            if not line.strip().startswith("--"))
        queries = [q.strip() for q in sql_code.split(";")
                   if "SELECT" in q.upper()]
        eq("analysis query count", len(queries), 8)
        results_q = []
        for qi, q in enumerate(queries, 1):
            try:
                results_q.append(conn.execute(q).fetchall())
                check(f"analysis query {qi} executes", True)
            except sqlite3.Error as exc:
                results_q.append([])
                check(f"analysis query {qi} executes", False, str(exc))
        q1 = {r[0]: r for r in results_q[0]}
        eq("query1 control conversion %", q1["control"][3],
           round(P["rate_control"] * 100, 3), 1e-9)
        eq("query1 treatment RPV", q1["treatment"][4],
           round(R["mean_treatment"], 2), 1e-9)
        eq("query7 weekly rows = 5 weeks x 2 arms",
           len(results_q[6]), 10)
        eq("query8 other experiment rows", len(results_q[7]), 4)
        conn.close()

    # ---- workbook: formulas live + LibreOffice recalc agrees ----
    from openpyxl import load_workbook
    book = OUT / "ab_test_workbook_SAMPLE.xlsx"
    recalc = OUT / ".recalc" / "ab_test_workbook_SAMPLE.xlsx"
    check("workbook exists", book.exists())
    check("recalc copy exists (run src/recalc.py)", recalc.exists())
    if book.exists():
        wb = load_workbook(book)
        eq("workbook sheets", wb.sheetnames,
           ["ReadMe", "Sample_Size", "Results", "Segments", "Guardrails",
            "Daily", "Decision", "Method"])
        formula_cells = [("Sample_Size", "B12"), ("Results", "H2"),
                         ("Results", "L2"), ("Results", "E9"),
                         ("Segments", "O2"), ("Segments", "O5"),
                         ("Guardrails", "E2"), ("Daily", "K36"),
                         ("Decision", "B6")]
        for sheet, coord in formula_cells:
            v = wb[sheet][coord].value
            check(f"formula live {sheet}!{coord}",
                  isinstance(v, str) and v.startswith("="), f"got {v!r}")
        all_formulas = [c.value for ws in wb.worksheets
                        for row in ws.iter_rows() for c in row
                        if isinstance(c.value, str)
                        and c.value.startswith("=")]
        check("no _xlfn. (post-2007) functions in workbook",
              not any("_xlfn" in f for f in all_formulas))
        check("workbook formula count > 300", len(all_formulas) > 300,
              f"got {len(all_formulas)}")
        holm_formula = wb["Segments"]["O2"].value
        check("Holm formula is order-independent (rank helper)",
              isinstance(holm_formula, str) and "P2<=P2" in holm_formula
              and isinstance(wb["Segments"]["P2"].value, str)
              and "RANK" in wb["Segments"]["P2"].value,
              f"got {holm_formula!r}")
    if recalc.exists():
        wb = load_workbook(recalc, data_only=True)
        eq("recalc n/arm", wb["Sample_Size"]["B12"].value,
           S["design"]["required_n_per_arm"])
        eq("recalc sensitivity MDE 5%", wb["Sample_Size"]["B19"].value,
           sens["0.05"])
        eq("recalc primary diff", wb["Results"]["H2"].value, P["diff"], 1e-9)
        eq("recalc primary p", wb["Results"]["L2"].value, P["p_value"], 1e-9)
        eq("recalc RPV diff", wb["Results"]["H5"].value, R["diff"], 1e-6)
        eq("recalc SRM p", wb["Results"]["E9"].value,
           S["srm"]["p_value"], 1e-9)
        eq("recalc mobile Holm p", wb["Segments"]["O2"].value,
           segs["mobile"]["p_holm"], 1e-9)
        eq("recalc new Holm p", wb["Segments"]["O3"].value,
           segs["new"]["p_holm"], 1e-9)
        eq("recalc guardrails all PASS",
           [wb["Guardrails"].cell(r, 5).value for r in range(2, 5)],
           ["PASS"] * 3)
        eq("recalc decision", wb["Decision"]["B6"].value, "SHIP")
        eq("recalc run length days (full weeks)",
           wb["Sample_Size"]["B15"].value, 35)
        eq("recalc days at traffic", wb["Sample_Size"]["B14"].value, 32)
        for row_i, mde_s in enumerate(
                sorted(sens, key=float), start=19):
            eq(f"recalc sensitivity MDE {mde_s}",
               wb["Sample_Size"].cell(row_i, 2).value, sens[mde_s])
        eq("recalc RPV p", wb["Results"]["L5"].value, R["p_value"], 1e-9)
        eq("recalc refund diff", wb["Results"]["H3"].value,
           G["refund_rate"]["diff"], 1e-12)
        eq("recalc error p", wb["Results"]["L4"].value,
           G["page_error_rate"]["p_value"], 1e-9)
        eq("recalc latency diff", wb["Results"]["H6"].value,
           G["mean_latency_ms"]["diff"], 1e-9)
        eq("recalc SRM chi2", wb["Results"]["D9"].value,
           S["srm"]["chi2"], 1e-9)
        eq("recalc SRM planned share", wb["Results"]["F9"].value, 0.5)
        eq("recalc AOV control", wb["Results"]["F7"].value,
           S["aov_pkr"]["control"], 1e-9)
        seg_sheet = {wb["Segments"].cell(r, 1).value: r
                     for r in range(2, 6)}
        for name, r in seg_sheet.items():
            eq(f"recalc segment {name} Holm",
               wb["Segments"].cell(r, 15).value, segs[name]["p_holm"],
               1e-9)
            eq(f"recalc segment {name} Bonferroni",
               wb["Segments"].cell(r, 14).value,
               segs[name]["p_bonferroni"], 1e-9)
        eq("recalc decision checks",
           [wb["Decision"].cell(r, 2).value for r in range(2, 6)],
           ["PASS"] * 4)
        eq("recalc daily day14 cum p", wb["Daily"]["K15"].value,
           float(daily[13]["cum_p"]), 1e-5)
        eq("recalc daily final cum p", wb["Daily"]["K36"].value,
           P["p_value"], 1e-9)
        errors = [(ws.title, c.coordinate, c.value)
                  for ws in wb.worksheets for row in ws.iter_rows()
                  for c in row if isinstance(c.value, str)
                  and c.value.startswith("#")]
        eq("recalc error cells", errors, [])

    # ---- charts + PDF ----
    for name in ("conversion_by_day.png", "segment_forest.png",
                 "power_curve.png", "guardrails_srm.png"):
        f = OUT / name
        check(f"chart {name} exists >10KB",
              f.exists() and f.stat().st_size > 10000)
    pdf = OUT / "ab_test_report_SAMPLE.pdf"
    check("PDF exists >50KB", pdf.exists() and pdf.stat().st_size > 50000)
    if pdf.exists():
        pages = len(re.findall(rb"/Type\s*/Page[^s]", pdf.read_bytes()))
        check("PDF page count 4-7", 4 <= pages <= 7, f"got {pages}")
        try:
            text = subprocess.run(["pdftotext", str(pdf), "-"],
                                  capture_output=True, text=True,
                                  timeout=60).stdout
            for needle in ("SHIP", "4.97%", "5.41%", "SAMPLE",
                           "inconclusive", "Holm",
                           f"{P['rel_ci_low']:+.1%}",
                           f"{P['rel_ci_high']:+.1%}",
                           f"{R['rel_lift']:+.1%}",
                           f"{pk['false_positive_if_peek_daily']:.0%}",
                           "31,413", "127,487", "18 weeks"):
                check(f"PDF contains {needle!r}", needle in text)
            check("PDF does not carry stale +7.9% RPV claim",
                  "+7.9%" not in text)
        except (FileNotFoundError, subprocess.TimeoutExpired):
            check("pdftotext available for PDF check", False)

    # ---- docs carry the exact headline numbers ----
    readme = (ROOT / "README.md").read_text("utf-8")
    for needle in ("36,057", "35,928", "4.97%", "5.41%", "+9.0%",
                   "p=0.007", "32,607", "SHIP", "SAMPLE",
                   "Hazara Bazaar Online", "127,487", "14,818",
                   f"{pk['false_positive_if_peek_daily']:.1%}",
                   f"{P['rel_ci_low']:+.1%}", f"{P['rel_ci_high']:+.1%}",
                   "31,413", "38.4", "0.631"):
        check(f"README contains {needle!r}", needle in readme)
    check("README has no stale peeking/rel-CI claims",
          "28.6%" not in readme and "+15.5%" not in readme)
    package = (ROOT / "PACKAGE-NOTE.md").read_text("utf-8")
    for needle in ("$20", "$65", "$140"):
        check(f"PACKAGE-NOTE contains {needle!r}", needle in package)
    licence = (ROOT / "LICENSE").read_bytes()
    eq("LICENSE is canonical 270 bytes", len(licence), 270)
    check("LICENSE is All Rights Reserved",
          b"All Rights Reserved" in licence)

    print(f"\n{passed} checks passed, {failed} failed")
    if failed:
        print("FAILURES:")
        for f in failures:
            print(f"  - {f}")
        sys.exit(1)


if __name__ == "__main__":
    main()
