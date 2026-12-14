#!/usr/bin/env python3
"""Build outputs/ab_test_workbook_SAMPLE.xlsx with LIVE formulas.

Every derived number is an Excel formula over the input counts/sums,
so a client can change the baseline/MDE/traffic on Sample_Size (or
paste their own counts on Results) and watch the design and verdict
update. Only classic functions are used (NORMSINV, NORMSDIST, TDIST,
TINV, CHIDIST) so the file recalculates identically in Excel and
LibreOffice — no post-2007 functions, no _xlfn. prefixes needed.

Sheets: ReadMe, Sample_Size, Results, Segments, Guardrails, Daily,
Decision, Method.

Run: python3 src/build_workbook.py   (after src/analysis.py)
"""
import csv
import json
from collections import defaultdict
from pathlib import Path

from openpyxl import Workbook
from openpyxl.styles import Alignment, Font, PatternFill
from openpyxl.utils import get_column_letter

ROOT = Path(__file__).resolve().parents[1]
RAW, OUT = ROOT / "data" / "raw", ROOT / "outputs"
HDR = PatternFill("solid", fgColor="1F3864")
HDR_FONT = Font(color="FFFFFF", bold=True)
INPUT_FILL = PatternFill("solid", fgColor="FFF2CC")
BOLD = Font(bold=True)


def style_header(ws, row, ncols):
    for c in range(1, ncols + 1):
        cell = ws.cell(row=row, column=c)
        cell.fill, cell.font = HDR, HDR_FONT
        cell.alignment = Alignment(horizontal="center", wrap_text=True)


def widths(ws, spec):
    for col, w in spec.items():
        ws.column_dimensions[col].width = w


def main():
    S = json.loads((OUT / "experiment_summary.json").read_text("utf-8"))
    with open(RAW / "daily_segments_SAMPLE.csv", newline="",
              encoding="utf-8") as fh:
        rows = list(csv.DictReader(fh))
    tot = defaultdict(int)
    for r in rows:
        for k in ("assigned_visitors", "conversions", "revenue_pkr",
                  "revenue_sumsq_pkr2", "refunded_orders", "page_errors",
                  "latency_sum_ms", "latency_sumsq_ms2"):
            tot[(r["arm"], k)] += int(r[k])
    C = lambda k: tot[("control", k)]      # noqa: E731
    T = lambda k: tot[("treatment", k)]    # noqa: E731

    wb = Workbook()

    # ---- ReadMe ----
    ws = wb.active
    ws.title = "ReadMe"
    widths(ws, {"A": 110})
    D = S["design"]
    lines = [
        "P48 — A/B Test & Experiment Analysis Pack (SAMPLE)",
        "",
        f"Client (SAMPLE): {S['business']}. {S['experiment']}: "
        f"{D['change']}, {S['period']['start']} to "
        f"{S['period']['end']} ({S['period']['days']} days).",
        "",
        "Yellow cells are inputs. Everything else is a live formula.",
        "Sample_Size: change baseline / MDE / alpha / power / traffic "
        "and the required sample size updates.",
        "Results: paste your own counts/sums in the yellow columns; "
        "rates, CIs, z/t and p-values recalculate.",
        "Segments: the Holm correction is a live, order-independent "
        "formula (rank helper column), so pasting new counts cannot "
        "silently break it.",
        f"Decision: the pre-registered ship rule applied mechanically "
        f"to the live cells. On this SAMPLE data it says "
        f"{S['decision']}.",
        "",
        "All data here is synthetic demo data, never real "
        "client work. Method and limits: Method sheet + docs/method.md.",
    ]
    for i, text in enumerate(lines, 1):
        ws.cell(row=i, column=1, value=text)
    ws["A1"].font = Font(bold=True, size=14)
    for r in range(1, len(lines) + 1):
        ws.cell(row=r, column=1).alignment = Alignment(wrap_text=True)
        ws.row_dimensions[r].height = 30 if len(lines[r - 1]) > 100 else 16

    # ---- Sample_Size ----
    ws = wb.create_sheet("Sample_Size")
    widths(ws, {"A": 44, "B": 20, "C": 62})
    ws["A1"] = "Sample-size calculator (equal allocation, two-sided)"
    ws["A1"].font = Font(bold=True, size=13)
    inputs = [
        ("Baseline conversion rate (control)",
         D["design_baseline_rate"], "0.00%",
         "from the last 4 weeks of analytics, before the test"),
        ("Minimum detectable effect (relative)", D["mde_relative"], "0%",
         f"smallest lift worth shipping for; "
         f"{D['mde_relative']:.0%} of {D['design_baseline_rate']:.1%} = "
         f"+{D['design_baseline_rate'] * D['mde_relative'] * 100:.2f}pp"),
        ("Alpha (two-sided)", D["alpha_two_sided"], "0.00",
         "false-positive risk accepted"),
        ("Power", D["power"], "0%", "chance of detecting the MDE if real"),
        ("Expected visitors per day (both arms)",
         D["expected_visitors_per_day"], "#,##0",
         "eligible traffic only, after exclusions"),
    ]
    for i, (label, val, fmt, note) in enumerate(inputs, 2):
        ws.cell(row=i, column=1, value=label)
        c = ws.cell(row=i, column=2, value=val)
        c.fill, c.number_format = INPUT_FILL, fmt
        ws.cell(row=i, column=3, value=note)
    calc = [
        ("Treatment rate at MDE", "=B2*(1+B3)", "0.000%"),
        ("Pooled rate (design)", "=(B2+B8)/2", "0.000%"),
        ("z for alpha", "=NORMSINV(1-B4/2)", "0.0000"),
        ("z for power", "=NORMSINV(B5)", "0.0000"),
        ("Required visitors PER ARM",
         "=CEILING((B10*SQRT(2*B9*(1-B9))+B11*SQRT(B2*(1-B2)"
         "+B8*(1-B8)))^2/(B8-B2)^2,1)", "#,##0"),
        ("Required visitors total", "=2*B12", "#,##0"),
        ("Days at expected traffic", "=CEILING(B13/B6,1)", "#,##0"),
        ("Run length in DAYS, rounded UP to full weeks "
         "(never stop mid-week)", "=CEILING(B14/7,1)*7", "#,##0"),
    ]
    for i, (label, formula, fmt) in enumerate(calc, 8):
        ws.cell(row=i, column=1, value=label).font = BOLD if i == 12 else Font()
        c = ws.cell(row=i, column=2, value=formula)
        c.number_format = fmt
    ws["A17"] = "Sensitivity: required n per arm by MDE (live)"
    ws["A17"].font = BOLD
    ws["A18"], ws["B18"] = "MDE (relative)", "n per arm"
    style_header(ws, 18, 2)
    for i, mde in enumerate(
            sorted(float(k) for k in D["sensitivity_n_per_arm"]), 19):
        ws.cell(row=i, column=1, value=mde).number_format = "0%"
        formula = (
            f"=CEILING(($B$10*SQRT(2*(($B$2+$B$2*(1+A{i}))/2)"
            f"*(1-($B$2+$B$2*(1+A{i}))/2))+$B$11*SQRT($B$2*(1-$B$2)"
            f"+$B$2*(1+A{i})*(1-$B$2*(1+A{i}))))^2/($B$2*A{i})^2,1)")
        ws.cell(row=i, column=2, value=formula).number_format = "#,##0"
    ws["A25"] = ("Formula: n = [z_a*sqrt(2*pbar*(1-pbar)) + "
                 "z_b*sqrt(p1*(1-p1)+p2*(1-p2))]^2 / (p2-p1)^2, "
                 "per arm. Halving the MDE roughly quadruples n.")
    ws.merge_cells("A25:C25")
    ws["A25"].alignment = Alignment(wrap_text=True)
    ws.row_dimensions[25].height = 30

    # ---- Results ----
    ws = wb.create_sheet("Results")
    widths(ws, {"A": 30, "B": 13, "C": 15, "D": 13, "E": 15, "F": 13,
                "G": 13, "H": 13, "I": 13, "J": 13, "K": 10, "L": 11,
                "M": 17, "N": 17, "O": 15, "P": 15, "Q": 12, "R": 12})
    headers = ["Metric", "n control", "x / sum control", "n treatment",
               "x / sum treatment", "Control", "Treatment", "Diff (T-C)",
               "CI95 low", "CI95 high", "z / t", "p-value",
               "sumsq control", "sumsq treatment", "var control",
               "var treatment", "SE diff", "SE pooled / df"]
    for c, h in enumerate(headers, 1):
        ws.cell(row=1, column=c, value=h)
    style_header(ws, 1, len(headers))
    ws.freeze_panes = "B2"
    prop_rows = [
        ("Primary: conversion rate", C("assigned_visitors"),
         C("conversions"), T("assigned_visitors"), T("conversions")),
        ("Guardrail: refund rate (of orders)", C("conversions"),
         C("refunded_orders"), T("conversions"), T("refunded_orders")),
        ("Guardrail: page error rate", C("assigned_visitors"),
         C("page_errors"), T("assigned_visitors"), T("page_errors")),
    ]
    for i, (label, nc, xc, nt, xt) in enumerate(prop_rows, 2):
        ws.cell(row=i, column=1, value=label)
        for col, val in ((2, nc), (3, xc), (4, nt), (5, xt)):
            c = ws.cell(row=i, column=col, value=val)
            c.fill, c.number_format = INPUT_FILL, "#,##0"
        ws.cell(row=i, column=6, value=f"=C{i}/B{i}").number_format = "0.000%"
        ws.cell(row=i, column=7, value=f"=E{i}/D{i}").number_format = "0.000%"
        ws.cell(row=i, column=8, value=f"=G{i}-F{i}").number_format = "0.000%"
        ws.cell(row=i, column=17,
                value=f"=SQRT(F{i}*(1-F{i})/B{i}+G{i}*(1-G{i})/D{i})")
        ws.cell(row=i, column=18,
                value=f"=SQRT(((C{i}+E{i})/(B{i}+D{i}))"
                      f"*(1-(C{i}+E{i})/(B{i}+D{i}))*(1/B{i}+1/D{i}))")
        ws.cell(row=i, column=11, value=f"=H{i}/R{i}").number_format = "0.000"
        ws.cell(row=i, column=12,
                value=f"=2*(1-NORMSDIST(ABS(K{i})))").number_format = "0.0000"
        ws.cell(row=i, column=9,
                value=f"=H{i}-NORMSINV(0.975)*Q{i}").number_format = "0.000%"
        ws.cell(row=i, column=10,
                value=f"=H{i}+NORMSINV(0.975)*Q{i}").number_format = "0.000%"
    welch_rows = [
        ("Secondary: revenue / visitor (PKR)", C("assigned_visitors"),
         C("revenue_pkr"), T("assigned_visitors"), T("revenue_pkr"),
         C("revenue_sumsq_pkr2"), T("revenue_sumsq_pkr2")),
        ("Guardrail: mean latency (ms)", C("assigned_visitors"),
         C("latency_sum_ms"), T("assigned_visitors"), T("latency_sum_ms"),
         C("latency_sumsq_ms2"), T("latency_sumsq_ms2")),
    ]
    for i, (label, nc, sc, nt, st, sqc, sqt) in enumerate(welch_rows, 5):
        ws.cell(row=i, column=1, value=label)
        for col, val in ((2, nc), (3, sc), (4, nt), (5, st),
                         (13, sqc), (14, sqt)):
            c = ws.cell(row=i, column=col, value=val)
            c.fill, c.number_format = INPUT_FILL, "#,##0"
        ws.cell(row=i, column=6, value=f"=C{i}/B{i}").number_format = "#,##0.00"
        ws.cell(row=i, column=7, value=f"=E{i}/D{i}").number_format = "#,##0.00"
        ws.cell(row=i, column=8, value=f"=G{i}-F{i}").number_format = "#,##0.00"
        ws.cell(row=i, column=15, value=f"=(M{i}-B{i}*F{i}^2)/(B{i}-1)")
        ws.cell(row=i, column=16, value=f"=(N{i}-D{i}*G{i}^2)/(D{i}-1)")
        ws.cell(row=i, column=17,
                value=f"=SQRT(O{i}/B{i}+P{i}/D{i})").number_format = "0.000"
        ws.cell(row=i, column=18,
                value=f"=(O{i}/B{i}+P{i}/D{i})^2/((O{i}/B{i})^2/(B{i}-1)"
                      f"+(P{i}/D{i})^2/(D{i}-1))").number_format = "#,##0"
        ws.cell(row=i, column=11, value=f"=H{i}/Q{i}").number_format = "0.000"
        ws.cell(row=i, column=12,
                value=f"=TDIST(ABS(K{i}),R{i},2)").number_format = "0.0000"
        ws.cell(row=i, column=9,
                value=f"=H{i}-TINV(0.05,R{i})*Q{i}").number_format = "#,##0.00"
        ws.cell(row=i, column=10,
                value=f"=H{i}+TINV(0.05,R{i})*Q{i}").number_format = "#,##0.00"
    # AOV descriptive (row 7): revenue sum / conversions, no test.
    ws.cell(row=7, column=1,
            value="AOV (PKR, descriptive only — buyers are post-treatment)")
    ws.cell(row=7, column=6, value="=C5/C2").number_format = "#,##0.00"
    ws.cell(row=7, column=7, value="=E5/E2").number_format = "#,##0.00"
    ws.cell(row=7, column=8, value="=G7-F7").number_format = "#,##0.00"
    # SRM block (row 9), planned share is a yellow input so a
    # non-50/50 design is tested against its own plan.
    ws.cell(row=9, column=1, value="SRM check").font = BOLD
    ws.cell(row=9, column=2, value="=B2").number_format = "#,##0"
    ws.cell(row=9, column=3, value="=D2").number_format = "#,##0"
    share = ws.cell(row=9, column=6,
                    value=S["srm"]["planned_treatment_share"])
    share.fill, share.number_format = INPUT_FILL, "0.00%"
    ws.cell(row=9, column=4,
            value="=(B9-(B9+C9)*(1-F9))^2/((B9+C9)*(1-F9))"
                  "+(C9-(B9+C9)*F9)^2/((B9+C9)*F9)"
            ).number_format = "0.000"
    ws.cell(row=9, column=5, value="=CHIDIST(D9,1)").number_format = "0.0000"
    ws.cell(row=9, column=7, value="=C9/(B9+C9)").number_format = "0.00%"
    for col, label in ((2, "n control"), (3, "n treatment"),
                       (4, "chi-square"), (5, "SRM p-value"),
                       (6, "planned treatment share (input)"),
                       (7, "observed treatment share")):
        ws.cell(row=8, column=col, value=label).font = BOLD
    ws["A11"] = ("Read p-values with the CI: the CI is the range of true "
                 "effects consistent with the data. AOV has no p-value on "
                 "purpose — comparing buyers only breaks randomisation.")
    ws.merge_cells("A11:R11")
    ws["A11"].alignment = Alignment(wrap_text=True)

    # ---- Segments (sorted by raw p so Holm is a live column) ----
    ws = wb.create_sheet("Segments")
    widths(ws, {"A": 16, "B": 12, "C": 12, "D": 13, "E": 13, "F": 11,
                "G": 11, "H": 11, "I": 11, "J": 12, "K": 12, "L": 9,
                "M": 11, "N": 12, "O": 12, "P": 10})
    headers = ["Segment", "n control", "conv control", "n treatment",
               "conv treatment", "Rate C", "Rate T", "Diff", "Rel. lift",
               "CI95 low", "CI95 high", "z", "p raw", "p Bonferroni",
               "p Holm", "rank of p"]
    for c, h in enumerate(headers, 1):
        ws.cell(row=1, column=c, value=h)
    style_header(ws, 1, len(headers))
    ws.freeze_panes = "B2"
    segs = sorted(S["segments"], key=lambda s: s["p_value"])
    for i, s in enumerate(segs, 2):
        ws.cell(row=i, column=1, value=s["segment"])
        for col, val in ((2, s["n_control"]), (3, s["x_control"]),
                         (4, s["n_treatment"]), (5, s["x_treatment"])):
            c = ws.cell(row=i, column=col, value=val)
            c.fill, c.number_format = INPUT_FILL, "#,##0"
        ws.cell(row=i, column=6, value=f"=C{i}/B{i}").number_format = "0.000%"
        ws.cell(row=i, column=7, value=f"=E{i}/D{i}").number_format = "0.000%"
        ws.cell(row=i, column=8, value=f"=G{i}-F{i}").number_format = "0.000%"
        ws.cell(row=i, column=9, value=f"=H{i}/F{i}").number_format = "0.0%"
        se = f"SQRT(F{i}*(1-F{i})/B{i}+G{i}*(1-G{i})/D{i})"
        ws.cell(row=i, column=10,
                value=f"=H{i}-NORMSINV(0.975)*{se}").number_format = "0.000%"
        ws.cell(row=i, column=11,
                value=f"=H{i}+NORMSINV(0.975)*{se}").number_format = "0.000%"
        pooled = (f"SQRT(((C{i}+E{i})/(B{i}+D{i}))"
                  f"*(1-(C{i}+E{i})/(B{i}+D{i}))*(1/B{i}+1/D{i}))")
        ws.cell(row=i, column=12,
                value=f"=H{i}/{pooled}").number_format = "0.000"
        ws.cell(row=i, column=13,
                value=f"=2*(1-NORMSDIST(ABS(L{i})))").number_format = "0.0000"
        last = 1 + len(segs)
        ws.cell(row=i, column=14,
                value=f"=MIN(1,COUNTA($A$2:$A${last})*M{i})"
                ).number_format = "0.0000"
        # Rank helper (ties broken by row order), then Holm as the
        # max over every test ranked at or above this one — correct
        # in ANY row order, unlike a running max down a sorted list.
        ws.cell(row=i, column=16,
                value=f"=RANK(M{i},$M$2:$M${last},1)"
                      f"+COUNTIF($M$2:M{i},M{i})-1"
                ).number_format = "0"
        terms = ",".join(
            f"(COUNTA($A$2:$A${last})-P{j}+1)*M{j}*(P{j}<=P{i})"
            for j in range(2, last + 1))
        ws.cell(row=i, column=15,
                value=f"=MIN(1,MAX({terms}))").number_format = "0.0000"
    trap = [s for s in S["segments"]
            if s["p_value"] < 0.05 <= s["p_holm"]]
    trap_txt = ""
    if trap:
        t = trap[0]
        trap_txt = (f" '{t['segment']}' looks significant raw "
                    f"(p={t['p_value']:.3f}) and is not after "
                    f"correction (Holm p={t['p_holm']:.3f}).")
    ws["A7"] = (f"{len(segs)} segment tests = {len(segs)} chances to "
                f"fool yourself. Raw p<0.05 is not enough: judge "
                f"segments on Holm p." + trap_txt)
    ws.merge_cells("A7:P8")
    ws["A7"].alignment = Alignment(wrap_text=True, vertical="top")

    # ---- Guardrails ----
    ws = wb.create_sheet("Guardrails")
    widths(ws, {"A": 30, "B": 16, "C": 18, "D": 16, "E": 12, "F": 52})
    headers = ["Guardrail", "Diff (T-C)", "CI95 upper bound",
               "Pre-set margin", "Verdict", "Rule"]
    for c, h in enumerate(headers, 1):
        ws.cell(row=1, column=c, value=h)
    style_header(ws, 1, len(headers))
    G = S["guardrails"]
    grows = [
        ("Refund rate (pp)", "=Results!H3*100", "=Results!J3*100",
         G["refund_rate"]["margin_pp"]),
        ("Page error rate (pp)", "=Results!H4*100", "=Results!J4*100",
         G["page_error_rate"]["margin_pp"]),
        ("Mean latency (ms)", "=Results!H6", "=Results!J6",
         G["mean_latency_ms"]["margin"]),
    ]
    for i, (label, diff, upper, margin) in enumerate(grows, 2):
        ws.cell(row=i, column=1, value=label)
        ws.cell(row=i, column=2, value=diff).number_format = "0.000"
        ws.cell(row=i, column=3, value=upper).number_format = "0.000"
        c = ws.cell(row=i, column=4, value=margin)
        c.fill = INPUT_FILL
        ws.cell(row=i, column=5,
                value=f'=IF(C{i}<=D{i},"PASS","FAIL")').font = BOLD
        ws.cell(row=i, column=6,
                value="PASS only if the whole CI sits inside the margin "
                      "(non-inferiority), not just the point estimate")
    lat = G["mean_latency_ms"]
    ws["A6"] = (f"Latency diff is {lat['diff']:+.0f}ms "
                f"(p={'<0.001' if lat['p_value'] < 0.001 else round(lat['p_value'], 3)}) "
                f"against a +{lat['margin']}ms margin: significance is "
                f"not the guardrail question, size against the "
                f"pre-set margin is.")
    ws.merge_cells("A6:F7")
    ws["A6"].alignment = Alignment(wrap_text=True, vertical="top")

    # ---- Daily ----
    ws = wb.create_sheet("Daily")
    widths(ws, {"A": 13, "B": 12, "C": 12, "D": 13, "E": 13, "F": 11,
                "G": 11, "H": 12, "I": 12, "J": 11, "K": 11})
    headers = ["Date", "n control", "conv control", "n treatment",
               "conv treatment", "Rate C", "Rate T", "Cum. diff",
               "Cum. rel. lift", "Cum. z", "Cum. p"]
    for c, h in enumerate(headers, 1):
        ws.cell(row=1, column=c, value=h)
    style_header(ws, 1, len(headers))
    ws.freeze_panes = "B2"
    with open(OUT / "daily_SAMPLE.csv", newline="", encoding="utf-8") as fh:
        daily = list(csv.DictReader(fh))
    for i, d in enumerate(daily, 2):
        ws.cell(row=i, column=1, value=d["date"])
        for col, key in ((2, "n_control"), (3, "conv_control"),
                         (4, "n_treatment"), (5, "conv_treatment")):
            c = ws.cell(row=i, column=col, value=int(d[key]))
            c.fill, c.number_format = INPUT_FILL, "#,##0"
        ws.cell(row=i, column=6, value=f"=C{i}/B{i}").number_format = "0.00%"
        ws.cell(row=i, column=7, value=f"=E{i}/D{i}").number_format = "0.00%"
        ws.cell(row=i, column=8,
                value=f"=SUM($E$2:E{i})/SUM($D$2:D{i})"
                      f"-SUM($C$2:C{i})/SUM($B$2:B{i})").number_format = "0.000%"
        ws.cell(row=i, column=9,
                value=f"=H{i}/(SUM($C$2:C{i})/SUM($B$2:B{i}))"
                ).number_format = "0.0%"
        ws.cell(row=i, column=10,
                value=f"=H{i}/SQRT(((SUM($C$2:C{i})+SUM($E$2:E{i}))"
                      f"/(SUM($B$2:B{i})+SUM($D$2:D{i})))"
                      f"*(1-(SUM($C$2:C{i})+SUM($E$2:E{i}))"
                      f"/(SUM($B$2:B{i})+SUM($D$2:D{i})))"
                      f"*(1/SUM($B$2:B{i})+1/SUM($D$2:D{i})))"
                ).number_format = "0.000"
        ws.cell(row=i, column=11,
                value=f"=2*(1-NORMSDIST(ABS(J{i})))").number_format = "0.0000"
    last = len(daily) + 2
    ws.cell(row=last, column=1,
            value=f"Cumulative p is shown to expose peeking, not to "
                  f"use: stopping at the first p<0.05 inflates false "
                  f"positives to "
                  f"~{S['peeking']['false_positive_if_peek_daily']:.0%} "
                  f"(see Method). The run length was fixed at "
                  f"{S['period']['days']} days before launch.")
    ws.merge_cells(start_row=last, start_column=1, end_row=last + 1,
                   end_column=11)
    ws.cell(row=last, column=1).alignment = Alignment(wrap_text=True,
                                                      vertical="top")

    # ---- Decision ----
    ws = wb.create_sheet("Decision")
    widths(ws, {"A": 52, "B": 16, "C": 58})
    ws["A1"] = "Pre-registered ship rule (written before launch)"
    ws["A1"].font = Font(bold=True, size=13)
    checks = [
        ("1. SRM check passes (p > 0.001)",
         '=IF(Results!E9>0.001,"PASS","FAIL")',
         "assignment actually random; if this fails, fix the bug and "
         "rerun — do not interpret the effect"),
        (f"2. Primary metric p < {D['alpha_two_sided']}",
         f'=IF(Results!L2<{D["alpha_two_sided"]},"PASS","FAIL")', 
         "two-proportion z-test on conversion rate"),
        ("3. Primary 95% CI excludes zero (lower bound > 0)",
         '=IF(Results!I2>0,"PASS","FAIL")',
         "the whole plausible range is a gain, not just the point"),
        ("4. Every guardrail CI inside its margin",
         '=IF(COUNTIF(Guardrails!E2:E4,"PASS")=3,"PASS","FAIL")',
         f"refunds +{G['refund_rate']['margin_pp']}pp, page errors "
         f"+{G['page_error_rate']['margin_pp']}pp, latency "
         f"+{G['mean_latency_ms']['margin']}ms"),
    ]
    for i, (label, formula, note) in enumerate(checks, 2):
        ws.cell(row=i, column=1, value=label)
        ws.cell(row=i, column=2, value=formula).font = BOLD
        ws.cell(row=i, column=3, value=note)
    ws.cell(row=6, column=1, value="DECISION").font = Font(bold=True, size=13)
    c = ws.cell(row=6, column=2,
                value='=IF(COUNTIF(B2:B5,"PASS")=4,"SHIP","DO NOT SHIP")')
    c.font = Font(bold=True, size=13)
    ws.cell(row=6, column=3,
            value="mechanical: all four must pass. Segments and "
                  "secondary metrics inform rollout/monitoring, they "
                  "do not override the rule")
    P = S["primary_conversion"]
    ws.cell(row=8, column=1,
            value=f"Expected gain to plan on: use the CI, not the "
                  f"point estimate — conversion "
                  f"{P['ci_low'] * 100:+.2f}pp to "
                  f"{P['ci_high'] * 100:+.2f}pp "
                  f"({P['rel_ci_low']:+.1%} to {P['rel_ci_high']:+.1%} "
                  f"relative, log risk-ratio CI). Monitor desktop "
                  f"and latency after rollout.")
    ws.merge_cells("A8:C9")
    ws["A8"].alignment = Alignment(wrap_text=True, vertical="top")

    # ---- Method ----
    ws = wb.create_sheet("Method")
    widths(ws, {"A": 112})
    broken = S["other_experiments"].get("EXP-02-banner-BROKEN", {})
    under = S["other_experiments"].get("EXP-03-shipping-threshold", {})
    pk = S["peeking"]
    method = [
        "Method in one page (full version: docs/method.md)",
        "",
        "DESIGN FIRST: hypothesis, primary metric, MDE, alpha, power, "
        "sample size and run length are written before launch "
        "(docs/experiment-design.md). Run whole weeks; weekday mix "
        "otherwise fakes an effect.",
        "SRM BEFORE RESULTS: chi-square test of the observed split vs "
        "the planned split. p<0.001 means assignment is broken"
        + (f" (EXP-02 in this pack: "
           f"{broken['srm']['observed_treatment_share']:.0%} treatment, "
           f"chi2={broken['srm']['chi2']:.1f}, p<0.001)"
           if broken else "")
        + " — stop, fix, rerun. Never 'adjust' a broken test into a "
          "result.",
        "PRIMARY: two-proportion z-test (pooled SE for z, unpooled SE "
        "for the 95% CI; relative lift CI by log risk ratio). Report "
        "diff in pp AND relative lift, always with the CI.",
        "SECONDARY: revenue per visitor by Welch t-test from sums and "
        "sums of squares. AOV is descriptive only — it conditions on "
        "buying, which the treatment itself changes.",
        "GUARDRAILS: non-inferiority vs pre-set margins on the CI "
        "upper bound. A significant-but-tiny latency increase passes; "
        "a non-significant-but-possibly-large refund increase fails.",
        f"SEGMENTS: pre-registered cuts only, Holm-corrected. A "
        f"segment that is 'significant' while another is not does not "
        f"prove the effects differ — test the interaction (here "
        f"p={S['interaction_device']['p_value']:.2f}).",
        f"PEEKING: checking daily and stopping at p<0.05 turns a "
        f"{pk['alpha']:.0%} false-positive rate into "
        f"~{pk['false_positive_if_peek_daily']:.0%} over "
        f"{pk['days']} looks (simulated, {pk['sims']:,} null "
        f"experiments). Fix the run length, or use a sequential "
        f"boundary (Bonferroni per-look alpha "
        f"{pk['bonferroni_alpha_per_look']:.4f}, "
        f"|z|>{pk['bonferroni_z_threshold']:.2f}, is the simple "
        f"conservative version).",
        ("INCONCLUSIVE IS AN ANSWER: "
         + (f"EXP-03 ({under['primary']['n_control']:,}/arm) gives "
            f"{under['primary']['diff'] * 100:+.2f}pp with CI "
            f"{under['primary']['ci_low'] * 100:+.2f}pp to "
            f"{under['primary']['ci_high'] * 100:+.2f}pp and "
            f"~{under['achieved_power_mde10']:.0%} power for a "
            f"{D['mde_relative']:.0%} MDE. That is 'we don't know', "
            f"not 'no effect'. The honest output is the required n "
            f"({under['required_n_per_arm_mde10']:,}/arm at the "
            f"observed control rate) and a decision to rerun or drop "
            f"the idea." if under else
            "a CI straddling zero is 'we don't know', not 'no effect'.")),
        "LIMITS: normal approximations (fine at these n, checked "
        "against scipy/statsmodels in src/checks.py); aggregates "
        "cannot do CUPED or user-level clustering — with visitor-"
        "level data and a pre-period covariate, CUPED would tighten "
        "the CI. SAMPLE data throughout.",
    ]
    for i, text in enumerate(method, 1):
        cell = ws.cell(row=i, column=1, value=text)
        cell.alignment = Alignment(wrap_text=True, vertical="top")
        ws.row_dimensions[i].height = 42 if len(text) > 150 else 16
    ws["A1"].font = Font(bold=True, size=13)

    for sheet in wb.worksheets:
        sheet.sheet_properties.pageSetUpPr.fitToPage = True
        sheet.page_setup.orientation = "landscape"
        sheet.page_setup.fitToWidth = 1
        sheet.page_setup.fitToHeight = 0
    out = OUT / "ab_test_workbook_SAMPLE.xlsx"
    wb.save(out)
    print(f"wrote {out} (8 sheets, live formulas)")


if __name__ == "__main__":
    main()
