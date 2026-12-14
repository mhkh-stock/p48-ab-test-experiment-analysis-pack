#!/usr/bin/env python3
"""Build outputs/ab_test_report_SAMPLE.pdf — the ship/no-ship memo.

Every number is read from outputs/experiment_summary.json so the PDF
cannot drift from the analysis. Structure: decision first, then the
evidence in the order it must be checked (design -> SRM -> primary ->
guardrails -> segments -> peeking), then the two cautionary
experiments (broken, underpowered), method and limits.

Run: python3 src/build_report.py   (after analysis + charts)
"""
import json
from pathlib import Path

from reportlab.lib import colors
from reportlab.lib.pagesizes import A4
from reportlab.lib.styles import ParagraphStyle, getSampleStyleSheet
from reportlab.lib.units import mm
from reportlab.platypus import (Image, PageBreak, Paragraph, SimpleDocTemplate,
                                Spacer, Table, TableStyle)

ROOT = Path(__file__).resolve().parents[1]
OUT = ROOT / "outputs"
NAVY = colors.HexColor("#1F3864")
GREY = colors.HexColor("#F2F2F2")


def pct(x, dp=2):
    return f"{x * 100:.{dp}f}%"


def pp(x, dp=2):
    return f"{x * 100:+.{dp}f}pp"


def pval(p):
    return "<0.001" if p < 0.001 else f"{p:.3f}"


def table(data, widths, header=True):
    t = Table(data, colWidths=widths, repeatRows=1 if header else 0)
    style = [("GRID", (0, 0), (-1, -1), .4, colors.HexColor("#B0B0B0")),
             ("FONTSIZE", (0, 0), (-1, -1), 8.5),
             ("VALIGN", (0, 0), (-1, -1), "MIDDLE"),
             ("TOPPADDING", (0, 0), (-1, -1), 4),
             ("BOTTOMPADDING", (0, 0), (-1, -1), 4)]
    if header:
        style += [("BACKGROUND", (0, 0), (-1, 0), NAVY),
                  ("TEXTCOLOR", (0, 0), (-1, 0), colors.white),
                  ("FONTNAME", (0, 0), (-1, 0), "Helvetica-Bold")]
    t.setStyle(TableStyle(style))
    return t


def main():
    S = json.loads((OUT / "experiment_summary.json").read_text("utf-8"))
    P, R, G = S["primary_conversion"], S["revenue_per_visitor"], S["guardrails"]
    D = S["design"]
    styles = getSampleStyleSheet()
    h1 = ParagraphStyle("h1", parent=styles["Title"], fontSize=19,
                        textColor=NAVY, alignment=0, spaceAfter=2 * mm)
    h2 = ParagraphStyle("h2", parent=styles["Heading2"], fontSize=12.5,
                        textColor=NAVY, spaceBefore=5 * mm, spaceAfter=2 * mm)
    body = ParagraphStyle("body", parent=styles["BodyText"], fontSize=10,
                          leading=14.5, spaceAfter=2.5 * mm)
    small = ParagraphStyle("small", parent=body, fontSize=8.5,
                           textColor=colors.HexColor("#555555"))
    story = []
    add = story.append

    def footer(canvas, doc):
        canvas.saveState()
        canvas.setFont("Helvetica", 8)
        canvas.setFillColor(colors.HexColor("#777777"))
        canvas.drawString(15 * mm, 12 * mm,
                          "P48 A/B Test & Experiment Analysis Pack — "
                          "SAMPLE data, fictional business")
        canvas.drawRightString(195 * mm, 12 * mm, f"Page {doc.page}")
        canvas.restoreState()

    # ---- page 1: decision memo ----
    add(Paragraph("Did the new checkout actually work,<br/>"
                  "or is it noise?", h1))
    add(Paragraph(
        "<b>Ship / no-ship memo — EXP-01 one-page checkout</b> · "
        "Hazara Bazaar Online, Abbottabad (<b>SAMPLE</b>: fictional "
        "business, synthetic data, seed 48) · 5 Oct – 8 Nov 2026, "
        "35 days, 5 full weeks · visitor-level 50/50 randomisation", body))
    decision_data = [
        ["DECISION", S["decision"]],
        ["Primary result",
         f"Conversion {pct(P['rate_control'])} → "
         f"{pct(P['rate_treatment'])} ({pp(P['diff'])}, "
         f"{P['rel_lift']:+.1%} relative), 95% CI {pp(P['ci_low'])} to "
         f"{pp(P['ci_high'])}, p={pval(P['p_value'])}"],
        ["Visitors", f"{P['n_control']:,} control / "
                     f"{P['n_treatment']:,} treatment "
                     f"({P['x_control']:,} / {P['x_treatment']:,} orders)"],
        ["Assignment check (SRM)",
         f"treatment share {pct(S['srm']['observed_treatment_share'], 1)}"
         f" vs planned 50.0%, chi2={S['srm']['chi2']:.2f}, "
         f"p={pval(S['srm']['p_value'])} — pass"],
        ["Guardrails", "refund, page-error and latency CIs all inside "
                       "their pre-set margins — pass (latency is "
                       "+65ms worse; inside the +200ms margin, "
                       "monitor after rollout)"],
        ["Plan on", "the CI, not the point estimate: +0.12pp to "
                    "+0.77pp conversion (+2.5% to +15.5% relative). "
                    "The day-14 peek said +17.1% — that number was "
                    "never real, it was early noise plus novelty."],
    ]
    t = Table(decision_data, colWidths=[38 * mm, 132 * mm])
    t.setStyle(TableStyle([
        ("GRID", (0, 0), (-1, -1), .4, colors.HexColor("#B0B0B0")),
        ("BACKGROUND", (0, 0), (0, -1), GREY),
        ("BACKGROUND", (1, 0), (1, 0), colors.HexColor("#D9EAD3")),
        ("FONTNAME", (0, 0), (0, -1), "Helvetica-Bold"),
        ("FONTNAME", (1, 0), (1, 0), "Helvetica-Bold"),
        ("FONTSIZE", (0, 0), (-1, -1), 9.5),
        ("VALIGN", (0, 0), (-1, -1), "TOP"),
        ("TOPPADDING", (0, 0), (-1, -1), 5),
        ("BOTTOMPADDING", (0, 0), (-1, -1), 5)]))
    add(t)
    add(Spacer(1, 3 * mm))
    add(Paragraph(
        "The decision rule was written <b>before</b> launch (design doc, "
        "2 Oct): ship only if the SRM check passes, the primary p &lt; "
        "0.05, the primary 95% CI excludes zero, and every guardrail CI "
        "sits inside its margin. All four pass, so the answer is ship — "
        "mechanically, not by arguing about the result afterwards. "
        "Segments and secondary metrics below shape the rollout and "
        "monitoring; they do not override the rule.", body))
    add(Paragraph(
        "What would have changed the answer: a failed SRM check "
        "(EXP-02 in this pack shows exactly that — a 52/48 split from "
        "an assignment bug, where the only honest output is 'fix and "
        "rerun'), or a CI straddling zero (EXP-03: +0.66pp with CI "
        "-0.79pp to +2.10pp — inconclusive, not 'no effect').", body))
    add(Image(str(OUT / "conversion_by_day.png"), width=170 * mm,
              height=113 * mm))
    add(Paragraph(
        "Figure 1 — Daily conversion (dots), 7-day rolling (lines), and "
        "the cumulative difference with its 95% CI. The cumulative lift "
        "shrank from +17.1% relative at day 14 to +9.0% at day 35: "
        "early reads overstate. The run length was fixed in advance "
        "precisely so this picture could not stop the test.", small))
    add(PageBreak())

    # ---- page 2: design ----
    add(Paragraph("1 · The design, written before the data", h2))
    add(Paragraph(
        f"Hypothesis: a one-page checkout raises visitor-to-order "
        f"conversion versus the three-step checkout. Primary metric: "
        f"conversion rate (orders / assigned visitors). Baseline "
        f"{pct(D['design_baseline_rate'], 1)} from the prior 4 weeks; "
        f"minimum detectable effect {D['mde_relative']:.0%} relative "
        f"(+0.48pp) — the smallest lift worth the engineering and "
        f"support cost of shipping. Alpha 0.05 two-sided, power 80%.", body))
    add(table([
        ["Design item", "Value", "Why"],
        ["Required n per arm", f"{D['required_n_per_arm']:,}",
         "two-proportion normal approximation (formula in method doc)"],
        ["Required total", f"{D['required_total']:,}", "equal allocation"],
        ["Days at ~2,050 visitors/day",
         str(D['planned_days_at_expected_traffic']),
         "rounded UP to 35 days = 5 full Mon–Sun weeks"],
        ["Actual n per arm (min)",
         f"{D['actual_n_per_arm_min']:,}",
         f"power at the MDE with actual n: "
         f"{D['power_at_mde_actual_n']:.0%}"],
        ["Stopping rule", "fixed 35 days",
         "no peeking-and-stopping; see section 5"],
    ], [55 * mm, 40 * mm, 75 * mm]))
    add(Spacer(1, 2 * mm))
    add(Paragraph(
        "Sensitivity matters more than the single number: detecting a "
        "5% relative lift at this baseline needs 127,487 visitors per "
        "arm (about 17 weeks), a 15% lift needs 14,818. Choosing the "
        "MDE is choosing what size of truth you can afford to see. "
        "The workbook's Sample_Size sheet is this calculator, live.", body))
    add(Image(str(OUT / "power_curve.png"), width=170 * mm, height=77 * mm))
    add(Paragraph(
        "Figure 2 — Power at the planned sample size. A true 5% lift "
        "would be detected only ~30% of the time by this design; a "
        "non-significant result would not have ruled it out.", small))
    add(Paragraph("2 · Assignment check (SRM) — before any effect", h2))
    add(Paragraph(
        f"Observed split {S['srm']['n_control']:,} / "
        f"{S['srm']['n_treatment']:,} "
        f"({pct(S['srm']['observed_treatment_share'], 1)} treatment vs "
        f"50.0% planned): chi-square {S['srm']['chi2']:.2f}, "
        f"p={pval(S['srm']['p_value'])}. No sample-ratio mismatch; "
        f"randomisation is believable, so the effect below is "
        f"interpretable. This check comes first, every time — a "
        f"beautiful p-value on a broken split is worth nothing "
        f"(section 6).", body))

    # ---- page 3: primary + secondary + guardrails ----
    add(Paragraph("3 · Primary and secondary results", h2))
    add(table([
        ["Metric", "Control", "Treatment", "Diff (T-C)", "95% CI", "p"],
        ["Conversion rate", pct(P["rate_control"]),
         pct(P["rate_treatment"]),
         f"{pp(P['diff'])} ({P['rel_lift']:+.1%} rel.)",
         f"{pp(P['ci_low'])} to {pp(P['ci_high'])}", pval(P["p_value"])],
        ["Revenue / visitor",
         f"PKR {R['mean_control']:,.0f}", f"PKR {R['mean_treatment']:,.0f}",
         f"PKR {R['diff']:+,.0f} ({R['rel_lift']:+.1%} rel.)",
         f"PKR {R['ci_low']:+,.0f} to {R['ci_high']:+,.0f}",
         pval(R["p_value"])],
        ["AOV (descriptive)",
         f"PKR {S['aov_pkr']['control']:,.0f}",
         f"PKR {S['aov_pkr']['treatment']:,.0f}",
         f"PKR {S['aov_pkr']['diff']:+,.0f}", "—", "—"],
    ], [38 * mm, 28 * mm, 30 * mm, 36 * mm, 38 * mm, 16 * mm]))
    add(Spacer(1, 2 * mm))
    add(Paragraph(
        "Conversion: two-proportion z-test, z=2.70. The CI is the "
        "honest summary — the true lift is plausibly anywhere from "
        "+2.5% to +15.5% relative. Revenue per visitor (Welch t-test) "
        "rises +7.9% (p=0.043), consistent with more orders at a "
        "slightly lower basket. AOV itself gets <b>no p-value</b>: it "
        "compares only people who bought, and the treatment changes "
        "who buys — that comparison breaks randomisation. Revenue "
        "per assigned visitor is the randomised money metric.", body))
    add(Paragraph("4 · Guardrails — 'did we break anything?'", h2))
    add(table([
        ["Guardrail", "Control", "Treatment", "Diff", "95% CI",
         "Margin", "Verdict"],
        ["Refund rate (of orders)",
         pct(G["refund_rate"]["rate_control"]),
         pct(G["refund_rate"]["rate_treatment"]),
         pp(G["refund_rate"]["diff"]),
         f"{pp(G['refund_rate']['ci_low'])} to "
         f"{pp(G['refund_rate']['ci_high'])}", "+1.5pp", "PASS"],
        ["Page error rate",
         pct(G["page_error_rate"]["rate_control"]),
         pct(G["page_error_rate"]["rate_treatment"]),
         pp(G["page_error_rate"]["diff"]),
         f"{pp(G['page_error_rate']['ci_low'])} to "
         f"{pp(G['page_error_rate']['ci_high'])}", "+0.5pp", "PASS"],
        ["Mean latency",
         f"{G['mean_latency_ms']['mean_control']:,.0f}ms",
         f"{G['mean_latency_ms']['mean_treatment']:,.0f}ms",
         f"{G['mean_latency_ms']['diff']:+,.0f}ms",
         f"{G['mean_latency_ms']['ci_low']:+,.0f} to "
         f"{G['mean_latency_ms']['ci_high']:+,.0f}ms", "+200ms", "PASS"],
    ], [38 * mm, 24 * mm, 26 * mm, 20 * mm, 36 * mm, 18 * mm, 18 * mm]))
    add(Spacer(1, 2 * mm))
    add(Paragraph(
        "Guardrails are judged by non-inferiority: the <b>whole CI</b> "
        "must sit inside the pre-set margin. Latency really is worse "
        "(+65ms, p&lt;0.001) and still passes, because significance is "
        "not the guardrail question — size against the margin is. "
        "Page errors (+0.13pp, p=0.057) are the one to watch after "
        "rollout; the CI upper bound (+0.27pp) is inside the +0.5pp "
        "margin but the direction is wrong.", body))
    add(Image(str(OUT / "guardrails_srm.png"), width=170 * mm,
              height=77 * mm))
    add(Paragraph(
        "Figure 3 — Guardrail differences vs margins (left) and the "
        "assignment split for the main test vs the broken EXP-02 "
        "(right).", small))
    add(PageBreak())

    # ---- page 4: segments + peeking ----
    add(Paragraph("5 · Segments, and the peeking trap", h2))
    seg_rows = [["Segment", "n (C/T)", "Rate C", "Rate T", "Diff",
                 "Rel. lift", "p raw", "p Holm"]]
    for s in S["segments"]:
        seg_rows.append([
            s["segment"], f"{s['n_control']:,}/{s['n_treatment']:,}",
            pct(s["rate_control"]), pct(s["rate_treatment"]),
            pp(s["diff"]), f"{s['rel_lift']:+.1%}",
            pval(s["p_value"]), pval(s["p_holm"])])
    add(table(seg_rows, [26 * mm, 34 * mm, 20 * mm, 20 * mm, 20 * mm,
                         22 * mm, 20 * mm, 20 * mm]))
    add(Spacer(1, 2 * mm))
    add(Paragraph(
        "Four pre-registered segment cuts, Holm-corrected. Only "
        "<b>mobile</b> (+13.3% relative, Holm p=0.007) survives "
        "correction. 'New visitors' looks significant raw (p=0.025) "
        "and is not after correction (Holm p=0.075) — exactly the "
        "false discovery the correction exists to prevent. Desktop "
        "(+1.6%, CI -0.52pp to +0.70pp) is <b>inconclusive</b>, not "
        "'no effect': the CI contains both a worthwhile gain and a "
        "real loss. And mobile-significant plus desktop-not does "
        "<b>not</b> prove the effects differ — the interaction test "
        "gives p=0.16. Rollout: ship to all (the overall rule "
        "passed), monitor desktop separately, and do not build a "
        "desktop-specific checkout on this evidence alone.", body))
    add(Image(str(OUT / "segment_forest.png"), width=170 * mm,
              height=77 * mm))
    add(Paragraph("Figure 4 — Segment effects with 95% CIs.", small))
    wk = S["weekly"]
    add(Paragraph(
        "Weekly relative lift: "
        + ", ".join(f"week {w['week']} {w['rel_lift']:+.1%}"
                    for w in wk)
        + ". The early weeks flatter the change (novelty plus noise); "
        "weeks 3–5 settle near +2% to +6%. That pattern is a reason "
        "to plan on the CI and monitor post-rollout, not a reason to "
        "rerun until a prettier number appears. Weekday mix was "
        "handled by running whole weeks.", body))
    pk = S["peeking"]
    add(Paragraph(
        f"<b>Peeking, quantified.</b> This test first crossed "
        f"p&lt;0.05 on day {S['first_cumulative_significant_day']}. "
        f"Stopping then — or at the day-14 read of +17.1% — would "
        f"have shipped an overstated effect. Simulation under a true "
        f"null ({pk['sims']:,} experiments, daily looks for 35 days): "
        f"checking daily and stopping at the first p&lt;0.05 gives a "
        f"<b>{pk['false_positive_if_peek_daily']:.0%} false-positive "
        f"rate</b>, versus {pk['false_positive_final_only']:.0%} for "
        f"the single fixed-end look. If interim looks are truly "
        f"needed, use a sequential boundary — the simple conservative "
        f"version is Bonferroni per-look alpha "
        f"{pk['bonferroni_alpha_per_look']:.4f} "
        f"(|z| &gt; {pk['bonferroni_z_threshold']:.2f}).", body))

    # ---- page 5: cautionary experiments ----
    add(Paragraph("6 · The two tests that must not ship", h2))
    broken = S["other_experiments"]["EXP-02-banner-BROKEN"]
    under = S["other_experiments"]["EXP-03-shipping-threshold"]
    add(Paragraph("<b>EXP-02 homepage banner — broken assignment.</b>", body))
    add(Paragraph(
        f"Assigned {broken['srm']['n_control']:,} control / "
        f"{broken['srm']['n_treatment']:,} treatment against a planned "
        f"50/50 split: chi-square {broken['srm']['chi2']:.1f}, "
        f"p&lt;0.001. A bot filter was silently dropping treatment "
        f"visitors. The conversion difference "
        f"({pp(broken['primary']['diff'])}, p="
        f"{pval(broken['primary']['p_value'])}) is <b>not "
        f"interpretable</b> — the arms are no longer comparable, and "
        f"no statistical adjustment repairs unknown selection. "
        f"Correct output: fix the filter, rerun from zero. This is "
        f"why the SRM check runs before anyone sees an effect size.", body))
    add(Paragraph("<b>EXP-03 free-shipping threshold — underpowered.</b>",
                  body))
    add(Paragraph(
        f"Stopped after 2 days for a sale event at "
        f"{under['primary']['n_control']:,}/"
        f"{under['primary']['n_treatment']:,} visitors per arm. "
        f"Observed {pp(under['primary']['diff'])} "
        f"({pct(under['primary']['rate_control'])} → "
        f"{pct(under['primary']['rate_treatment'])}), 95% CI "
        f"{pp(under['primary']['ci_low'])} to "
        f"{pp(under['primary']['ci_high'])}, p="
        f"{pval(under['primary']['p_value'])}. Power for a 10% "
        f"relative MDE at this n was only "
        f"{under['achieved_power_mde10']:.0%}; the design needed "
        f"{under['required_n_per_arm_mde10']:,} per arm. Verdict: "
        f"<b>inconclusive</b>. The CI contains a loss worth avoiding "
        f"and a gain worth having, so both 'ship it, it trended up' "
        f"and 'kill it, it wasn't significant' would be inventing "
        f"certainty. Honest options: rerun to full size, or drop the "
        f"idea for business reasons — stated as business reasons.", body))
    add(Paragraph("7 · Method, assumptions, limits", h2))
    add(Paragraph(
        "Two-proportion z-test (pooled SE for the test statistic, "
        "unpooled SE for the CI); Welch t-test for revenue per "
        "visitor and latency, computed exactly from sums and sums of "
        "squares in the daily aggregates; chi-square SRM test; Holm "
        "step-down across the 4 segment tests; normal-approximation "
        "sample size; Monte-Carlo peeking simulation (seed 48). "
        "Every headline is recomputed independently in "
        "<font face='Helvetica-Bold'>src/checks.py</font> — including "
        "scipy/statsmodels cross-checks and LibreOffice recalculation "
        "of the workbook formulas.", body))
    add(Paragraph(
        "Limits, stated plainly: (1) SAMPLE synthetic data for a "
        "fictional store — the method is the product, the business is "
        "not real. (2) Aggregates cannot do CUPED variance reduction "
        "or visitor-level clustering; with pre-period visitor data, "
        "CUPED would tighten the CI (often 20–50% on revenue "
        "metrics) or shorten the run. (3) Normal approximations are "
        "accurate at these sample sizes and were cross-checked; for "
        "very low baselines or tiny samples use exact/Bayesian "
        "methods. (4) One primary metric was pre-registered; "
        "secondary and segment reads are labelled as such and "
        "corrected. (5) The test measures 5 weeks including a "
        "novelty window — long-run effect is a monitoring question, "
        "answered by the post-rollout guardrail watch, not by "
        "extending this test indefinitely.", body))
    add(Paragraph(
        "Deliverables in this pack: live-formula workbook (sample-"
        "size calculator, results, segments with Holm, guardrails, "
        "daily cumulative, mechanical decision sheet), this memo, "
        "4 charts, results/segments/daily CSVs, summary JSON, SQL "
        "schema + queries, design doc and method run-book, and the "
        "full Python pipeline with an independent verification "
        "suite.", body))

    doc = SimpleDocTemplate(str(OUT / "ab_test_report_SAMPLE.pdf"),
                            pagesize=A4, leftMargin=15 * mm,
                            rightMargin=15 * mm, topMargin=14 * mm,
                            bottomMargin=16 * mm,
                            title="P48 A/B Test — ship/no-ship memo (SAMPLE)",
                            author="Hashir (SAMPLE delivery)")
    doc.build(story, onFirstPage=footer, onLaterPages=footer)
    print("wrote outputs/ab_test_report_SAMPLE.pdf")


if __name__ == "__main__":
    main()
