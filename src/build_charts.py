#!/usr/bin/env python3
"""P48 charts (4 PNGs) from outputs/experiment_summary.json + daily CSV.

Every annotation, title and margin is computed from the summary —
if the data flipped, the charts would say so instead of repeating
the SAMPLE story. The 7-day rolling conversion is visitor-weighted
(sum of conversions / sum of assigned), not a mean of daily rates.

  conversion_by_day.png  7-day rolling conversion by arm + cumulative
                         difference with 95% CI (the peeking picture)
  segment_forest.png     segment effects with 95% CI, Holm p labelled
  power_curve.png        power vs relative lift at the planned n
  guardrails_srm.png     guardrail differences vs pre-set margins,
                         plus assignment split (main vs broken test)

Run: python3 src/build_charts.py
"""
import csv
import json
from pathlib import Path

import matplotlib
matplotlib.use("Agg")
import matplotlib.pyplot as plt
import numpy as np

ROOT = Path(__file__).resolve().parents[1]
OUT = ROOT / "outputs"
C_CTRL, C_TRT, C_BAD, C_OK = "#4C6A92", "#C46A1B", "#B03A2E", "#2E7D52"
plt.rcParams.update({"figure.dpi": 150, "font.size": 9,
                     "axes.spines.top": False, "axes.spines.right": False})


def weighted_rolling(conv, n, w=7):
    conv, n = np.asarray(conv, float), np.asarray(n, float)
    return (np.convolve(conv, np.ones(w), mode="valid")
            / np.convolve(n, np.ones(w), mode="valid"))


def ptxt(p):
    return "<0.001" if p < 0.001 else f"{p:.3f}"


def main():
    S = json.loads((OUT / "experiment_summary.json").read_text("utf-8"))
    with open(OUT / "daily_SAMPLE.csv", newline="", encoding="utf-8") as fh:
        daily = list(csv.DictReader(fh))
    days = np.arange(1, len(daily) + 1)
    n_days = len(daily)
    weeks = n_days / 7

    # 1 — conversion by day + cumulative difference
    fig, (ax1, ax2) = plt.subplots(2, 1, figsize=(8.4, 5.6), sharex=True,
                                   gridspec_kw={"height_ratios": [1, 1]})
    rc = np.array([float(d["rate_control"]) * 100 for d in daily])
    rt = np.array([float(d["rate_treatment"]) * 100 for d in daily])
    ax1.plot(days, rc, ".", ms=4, color=C_CTRL, alpha=.45)
    ax1.plot(days, rt, ".", ms=4, color=C_TRT, alpha=.45)
    if n_days >= 7:
        roll_c = weighted_rolling(
            [int(d["conv_control"]) for d in daily],
            [int(d["n_control"]) for d in daily]) * 100
        roll_t = weighted_rolling(
            [int(d["conv_treatment"]) for d in daily],
            [int(d["n_treatment"]) for d in daily]) * 100
        ax1.plot(days[6:], roll_c, color=C_CTRL, lw=2,
                 label="Control (7-day rolling, visitor-weighted)")
        ax1.plot(days[6:], roll_t, color=C_TRT, lw=2,
                 label="Treatment (7-day rolling, visitor-weighted)")
    ax1.set_ylabel("Conversion rate (%)")
    ax1.set_title("EXP-01 checkout — conversion by day (SAMPLE)\n"
                  "dots = daily, lines = 7-day rolling", loc="left")
    ax1.legend(frameon=False, ncol=2, fontsize=8)
    diff = np.array([float(d["cum_diff_pp"]) for d in daily])
    lo = np.array([float(d["cum_ci_low_pp"]) for d in daily])
    hi = np.array([float(d["cum_ci_high_pp"]) for d in daily])
    ax2.fill_between(days, lo, hi, color=C_TRT, alpha=.18,
                     label="95% CI (cumulative)")
    ax2.plot(days, diff, color=C_TRT, lw=2,
             label="Cumulative difference (pp)")
    ax2.axhline(0, color="black", lw=.8)
    peek_day = min(14, n_days)
    peek_rel = daily[peek_day - 1]["cum_rel_lift_pct"]
    final_rel = daily[-1]["cum_rel_lift_pct"]
    if peek_rel and final_rel:
        ax2.axvline(peek_day, color="grey", ls="--", lw=1)
        ax2.annotate(
            f"day {peek_day} peek: {float(peek_rel):+.1f}% rel.\n"
            f"(final: {float(final_rel):+.1f}%)",
            xy=(peek_day, diff[peek_day - 1]),
            xytext=(peek_day + 2, diff[peek_day - 1] + .18), fontsize=8,
            arrowprops={"arrowstyle": "->", "lw": .8})
    week_txt = (f"{weeks:.0f} full weeks" if weeks == int(weeks)
                else f"{weeks:.1f} weeks")
    ax2.set_xlabel(f"Day of experiment (fixed {n_days}-day run, {week_txt})")
    ax2.set_ylabel("Cumulative diff. (pp)")
    ax2.legend(frameon=False, fontsize=8)
    fig.tight_layout()
    fig.savefig(OUT / "conversion_by_day.png")
    plt.close(fig)

    # 2 — segment forest plot
    segs = S["segments"] + [dict(S["primary_conversion"], segment="OVERALL",
                                 p_holm=None)]
    labels = [s["segment"] for s in segs][::-1]
    diffs = np.array([s["diff"] * 100 for s in segs][::-1])
    los = np.array([s["ci_low"] * 100 for s in segs][::-1])
    his = np.array([s["ci_high"] * 100 for s in segs][::-1])
    fig, ax = plt.subplots(figsize=(8.4, 3.8))
    y = np.arange(len(labels))
    colors = [C_OK if lab == "OVERALL" else C_CTRL for lab in labels]
    for i in range(len(labels)):
        ax.plot([los[i], his[i]], [y[i], y[i]], color=colors[i], lw=2)
        ax.plot(diffs[i], y[i], "o", color=colors[i])
        s = segs[::-1][i]
        rel = (f"{s['rel_lift']:+.1%} rel." if s["rel_lift"] is not None
               else "rel. lift undefined")
        note = (rel + (f", Holm p={s['p_holm']:.3f}"
                       if s["p_holm"] is not None
                       else f", p={s['p_value']:.4f}"))
        ax.annotate(note, xy=(his[i], y[i]), xytext=(6, 0),
                    textcoords="offset points", va="center", fontsize=8)
    ax.axvline(0, color="black", lw=.8)
    ax.set_yticks(y, labels)
    ax.set_xlabel("Conversion difference, treatment - control (percentage "
                  "points, 95% CI)")
    sig = [s["segment"] for s in S["segments"] if s["p_holm"] < 0.05]
    if len(sig) == 1:
        title = (f"Segment effects — only {sig[0]} survives Holm "
                 f"correction (SAMPLE)")
    elif sig:
        title = (f"Segment effects — {', '.join(sig)} survive Holm "
                 f"correction (SAMPLE)")
    else:
        title = "Segment effects — none survives Holm correction (SAMPLE)"
    ax.set_title(title, loc="left", fontsize=9)
    ax.set_xlim(min(los) - .15, max(his) + .55)
    fig.tight_layout()
    fig.savefig(OUT / "segment_forest.png")
    plt.close(fig)

    # 3 — power curve
    D = S["design"]
    curve = D["power_curve"]
    lifts = [c["rel_lift"] * 100 for c in curve]
    powers = [c["power"] * 100 for c in curve]
    fig, ax = plt.subplots(figsize=(8.4, 3.8))
    ax.plot(lifts, powers, color=C_CTRL, lw=2, marker="o", ms=4)
    ax.axhline(D["power"] * 100, color="grey", ls="--", lw=1)
    ax.axvline(D["mde_relative"] * 100, color=C_TRT, ls="--", lw=1)
    ax.annotate(f"MDE {D['mde_relative']:.0%} rel. at "
                f"n={D['required_n_per_arm']:,}/arm"
                f" → {D['power']:.0%} power",
                xy=(D["mde_relative"] * 100, D["power"] * 100),
                xytext=(D["mde_relative"] * 100 + 1, 62), fontsize=8,
                arrowprops={"arrowstyle": "->", "lw": .8})
    half = min(curve, key=lambda c: abs(c["rel_lift"]
                                        - D["mde_relative"] / 2))
    ax.annotate(f"a true {half['rel_lift']:.0%} lift would be\n"
                f"found only ~{half['power']:.0%} of the time",
                xy=(half["rel_lift"] * 100, half["power"] * 100),
                xytext=(2.2, 45), fontsize=8)
    ax.set_xlabel("True relative lift in conversion rate (%)")
    ax.set_ylabel("Power (%)")
    ax.set_ylim(0, 105)
    ax.set_title(f"Design power curve — baseline "
                 f"{D['design_baseline_rate']:.1%}, alpha "
                 f"{D['alpha_two_sided']} two-sided (SAMPLE design)",
                 loc="left")
    fig.tight_layout()
    fig.savefig(OUT / "power_curve.png")
    plt.close(fig)

    # 4 — guardrails vs margins + SRM split
    g = S["guardrails"]
    fig, (ax1, ax2) = plt.subplots(1, 2, figsize=(8.4, 3.8),
                                   gridspec_kw={"width_ratios": [1.5, 1]})
    names = [f"Refund rate\n(pp, margin +{g['refund_rate']['margin_pp']})",
             f"Page errors\n(pp, margin +{g['page_error_rate']['margin_pp']})",
             f"Latency\n(100s of ms, margin "
             f"+{g['mean_latency_ms']['margin'] / 100:.1f})"]
    vals = [g["refund_rate"]["diff"] * 100,
            g["page_error_rate"]["diff"] * 100,
            g["mean_latency_ms"]["diff"] / 100]
    los = [g["refund_rate"]["ci_low"] * 100,
           g["page_error_rate"]["ci_low"] * 100,
           g["mean_latency_ms"]["ci_low"] / 100]
    his = [g["refund_rate"]["ci_high"] * 100,
           g["page_error_rate"]["ci_high"] * 100,
           g["mean_latency_ms"]["ci_high"] / 100]
    margins = [g["refund_rate"]["margin_pp"],
               g["page_error_rate"]["margin_pp"],
               g["mean_latency_ms"]["margin"] / 100]
    y = np.arange(3)[::-1]
    for i in range(3):
        ax1.plot([los[i], his[i]], [y[i], y[i]], color=C_CTRL, lw=2)
        ax1.plot(vals[i], y[i], "o", color=C_CTRL)
        ax1.plot([margins[i], margins[i]], [y[i] - .32, y[i] + .32],
                 color=C_BAD, lw=2)
    ax1.axvline(0, color="black", lw=.8)
    ax1.set_yticks(y, names, fontsize=8)
    ax1.set_xlabel("Treatment - control (95% CI); red tick = margin")
    all_pass = all(v["within_margin"] for v in g.values())
    ax1.set_title("Guardrails: CI upper bound\n"
                  + ("inside every margin" if all_pass
                     else "OUTSIDE at least one margin"),
                  loc="left", fontsize=9)

    broken = S["other_experiments"].get("EXP-02-banner-BROKEN", {}).get("srm")
    labels2 = ["EXP-01\n(main)"]
    shares = [S["srm"]["observed_treatment_share"] * 100]
    bar_colors = [C_OK if S["srm"]["p_value"] > 0.001 else C_BAD]
    title2 = (f"SRM check: {shares[0]:.1f}% (p={ptxt(S['srm']['p_value'])}) "
              f"{'pass' if S['srm']['p_value'] > 0.001 else 'BROKEN'}")
    if broken:
        labels2.append("EXP-02\n(broken)")
        shares.append(broken["observed_treatment_share"] * 100)
        bar_colors.append(C_BAD if broken["p_value"] <= 0.001 else C_OK)
        title2 += (f"\nvs {shares[1]:.1f}% (p={ptxt(broken['p_value'])}) "
                   f"{'broken' if broken['p_value'] <= 0.001 else 'pass'}")
    ax2.bar(labels2, shares, color=bar_colors, width=.55)
    planned = S["srm"]["planned_treatment_share"] * 100
    ax2.axhline(planned, color="black", ls="--", lw=1)
    ax2.set_ylim(min(44, min(shares) - 4), max(54, max(shares) + 4))
    ax2.set_ylabel("Treatment share of assigned (%)")
    ax2.set_title(title2, loc="left", fontsize=9)
    for i, v in enumerate(shares):
        ax2.annotate(f"{v:.1f}%", xy=(i, v), xytext=(0, 4),
                     textcoords="offset points", ha="center", fontsize=9)
    fig.tight_layout()
    fig.savefig(OUT / "guardrails_srm.png")
    plt.close(fig)
    print("wrote 4 charts to outputs/")


if __name__ == "__main__":
    main()
