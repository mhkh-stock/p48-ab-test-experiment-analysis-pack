#!/usr/bin/env python3
"""P48 charts (4 PNGs) from outputs/experiment_summary.json + daily CSV.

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


def rolling(vals, w=7):
    return np.convolve(vals, np.ones(w) / w, mode="valid")


def main():
    S = json.loads((OUT / "experiment_summary.json").read_text("utf-8"))
    with open(OUT / "daily_SAMPLE.csv", newline="", encoding="utf-8") as fh:
        daily = list(csv.DictReader(fh))
    days = np.arange(1, len(daily) + 1)

    # 1 — conversion by day + cumulative difference
    fig, (ax1, ax2) = plt.subplots(2, 1, figsize=(8.4, 5.6), sharex=True,
                                   gridspec_kw={"height_ratios": [1, 1]})
    rc = np.array([float(d["rate_control"]) * 100 for d in daily])
    rt = np.array([float(d["rate_treatment"]) * 100 for d in daily])
    ax1.plot(days, rc, ".", ms=4, color=C_CTRL, alpha=.45)
    ax1.plot(days, rt, ".", ms=4, color=C_TRT, alpha=.45)
    ax1.plot(days[6:], rolling(rc), color=C_CTRL, lw=2,
             label="Control (7-day rolling)")
    ax1.plot(days[6:], rolling(rt), color=C_TRT, lw=2,
             label="Treatment (7-day rolling)")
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
    ax2.axvline(14, color="grey", ls="--", lw=1)
    ax2.annotate("day 14 peek: +17.1% rel.\n(final: +9.0%)", xy=(14, diff[13]),
                 xytext=(16, diff[13] + .18), fontsize=8,
                 arrowprops={"arrowstyle": "->", "lw": .8})
    ax2.set_xlabel("Day of experiment (fixed 35-day run, 5 full weeks)")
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
        note = (f"{s['rel_lift']:+.1%} rel." +
                (f", Holm p={s['p_holm']:.3f}" if s["p_holm"] is not None
                 else f", p={s['p_value']:.4f}"))
        ax.annotate(note, xy=(his[i], y[i]), xytext=(6, 0),
                    textcoords="offset points", va="center", fontsize=8)
    ax.axvline(0, color="black", lw=.8)
    ax.set_yticks(y, labels)
    ax.set_xlabel("Conversion difference, treatment - control (percentage "
                  "points, 95% CI)")
    ax.set_title("Segment effects — only mobile survives Holm correction; "
                 "desktop is inconclusive, not 'no effect' (SAMPLE)",
                 loc="left", fontsize=9)
    ax.set_xlim(min(los) - .15, max(his) + .55)
    fig.tight_layout()
    fig.savefig(OUT / "segment_forest.png")
    plt.close(fig)

    # 3 — power curve
    curve = S["design"]["power_curve"]
    lifts = [c["rel_lift"] * 100 for c in curve]
    powers = [c["power"] * 100 for c in curve]
    fig, ax = plt.subplots(figsize=(8.4, 3.8))
    ax.plot(lifts, powers, color=C_CTRL, lw=2, marker="o", ms=4)
    ax.axhline(80, color="grey", ls="--", lw=1)
    ax.axvline(10, color=C_TRT, ls="--", lw=1)
    ax.annotate(f"MDE 10% rel. at n={S['design']['required_n_per_arm']:,}/arm"
                " → 80% power", xy=(10, 80), xytext=(11, 62), fontsize=8,
                arrowprops={"arrowstyle": "->", "lw": .8})
    ax.annotate("a true 5% lift would be\nfound only ~30% of the time",
                xy=(5, 28), xytext=(2.2, 45), fontsize=8)
    ax.set_xlabel("True relative lift in conversion rate (%)")
    ax.set_ylabel("Power (%)")
    ax.set_ylim(0, 105)
    ax.set_title("Design power curve — baseline 4.8%, alpha 0.05 two-sided "
                 "(SAMPLE design)", loc="left")
    fig.tight_layout()
    fig.savefig(OUT / "power_curve.png")
    plt.close(fig)

    # 4 — guardrails vs margins + SRM split
    g = S["guardrails"]
    fig, (ax1, ax2) = plt.subplots(1, 2, figsize=(8.4, 3.8),
                                   gridspec_kw={"width_ratios": [1.5, 1]})
    names = ["Refund rate\n(pp, margin +1.5)", "Page errors\n(pp, margin +0.5)",
             "Latency\n(100s of ms, margin +2.0)"]
    vals = [g["refund_rate"]["diff"] * 100,
            g["page_error_rate"]["diff"] * 100,
            g["mean_latency_ms"]["diff"] / 100]
    los = [g["refund_rate"]["ci_low"] * 100,
           g["page_error_rate"]["ci_low"] * 100,
           g["mean_latency_ms"]["ci_low"] / 100]
    his = [g["refund_rate"]["ci_high"] * 100,
           g["page_error_rate"]["ci_high"] * 100,
           g["mean_latency_ms"]["ci_high"] / 100]
    margins = [1.5, 0.5, 2.0]
    y = np.arange(3)[::-1]
    for i in range(3):
        ax1.plot([los[i], his[i]], [y[i], y[i]], color=C_CTRL, lw=2)
        ax1.plot(vals[i], y[i], "o", color=C_CTRL)
        ax1.plot([margins[i], margins[i]], [y[i] - .32, y[i] + .32],
                 color=C_BAD, lw=2)
    ax1.axvline(0, color="black", lw=.8)
    ax1.set_yticks(y, names, fontsize=8)
    ax1.set_xlabel("Treatment - control (95% CI); red tick = margin")
    ax1.set_title("Guardrails: CI upper bound\ninside every margin",
                  loc="left", fontsize=9)

    broken = S["other_experiments"]["EXP-02-banner-BROKEN"]["srm"]
    labels2 = ["EXP-01\n(main)", "EXP-02\n(broken)"]
    shares = [S["srm"]["observed_treatment_share"] * 100,
              broken["observed_treatment_share"] * 100]
    ax2.bar(labels2, shares, color=[C_OK, C_BAD], width=.55)
    ax2.axhline(50, color="black", ls="--", lw=1)
    ax2.set_ylim(44, 54)
    ax2.set_ylabel("Treatment share of assigned (%)")
    ax2.set_title("SRM check: 49.9% (p=0.63) pass\nvs 48.0% (p<0.001) broken",
                  loc="left", fontsize=9)
    for i, v in enumerate(shares):
        ax2.annotate(f"{v:.1f}%", xy=(i, v), xytext=(0, 4),
                     textcoords="offset points", ha="center", fontsize=9)
    fig.tight_layout()
    fig.savefig(OUT / "guardrails_srm.png")
    plt.close(fig)
    print("wrote 4 charts to outputs/")


if __name__ == "__main__":
    main()
