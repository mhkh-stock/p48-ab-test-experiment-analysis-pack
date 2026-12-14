# P48 — A/B Test & Experiment Analysis Pack: did the change actually work, or is it noise?

**Client (SAMPLE):** Hazara Bazaar Online, Abbottabad — fictional
Pakistani e-commerce store · **Experiment:** EXP-01, one-page checkout
vs three-step checkout, 2026-10-05 → 2026-11-08 (35 days, 5 full
weeks) · **Decision: SHIP** · **Status: SAMPLE delivery on DEMO data**
**Tools:** Python (scipy, statsmodels cross-check) · SQL (SQLite) ·
Excel (live formulas) · reportlab · matplotlib
**Deliverable:** `outputs/ab_test_workbook_SAMPLE.xlsx` +
`outputs/ab_test_report_SAMPLE.pdf` (ship/no-ship memo) + 4 charts +
results/segments/daily CSVs — design, SRM check, significance with
CIs, segment guardrails, and a decision rule written before launch

> ⚠️ **What this is and is not.** Hazara Bazaar Online is a fictional
> business and the 71,985 assigned visitors are demo data, generated
> (seed 48) with planted traps: a mobile-driven effect, a novelty
> bump that inflates early reads, a broken-assignment experiment
> (EXP-02), and an underpowered one stopped early (EXP-03). No real
> business, person, phone or email is involved, and this is never
> claimed as real client work. The method — pre-registered design,
> SRM before effects, CIs over p-value worship, corrected segments,
> mechanical ship rule — is the product.

## Business question it answers

> "We changed the checkout. Conversion went up. Did the change
> actually work, or is it noise — and should we ship it?"

This pack answers with a number, a range, and a decision: **yes,
ship — +9.0% relative conversion lift, 95% CI +2.4% to +16.0%
(log risk-ratio CI),
p=0.007** — and shows every check that could have overturned that
answer, including two companion tests where the honest answer is
"broken, rerun" and "inconclusive, we don't know".

## Findings (computed from the SAMPLE data)

- **Design first.** Baseline 4.8%, MDE 10% relative (+0.48pp),
  alpha 0.05 two-sided, power 80% → **32,607 visitors per arm**
  (65,214 total, ~32 days at 2,050/day, rounded up to 35 days =
  5 full Mon–Sun weeks so weekday mix cannot fake an effect).
  Sensitivity: a 5% MDE would need 127,487/arm; 15% needs
  14,818/arm. The MDE is a business choice about what size of
  truth you can afford to see.
- **Assignment was clean (SRM check).** 36,057 control / 35,928
  treatment (49.9% treatment vs 50.0% planned), chi-square 0.23,
  p=0.631. Only after this passes is any effect interpretable.
- **Primary: conversion 4.97% → 5.41%** (1,791/36,057 vs
  1,945/35,928), diff **+0.45pp, +9.0% relative**, 95% CI
  **+0.12pp to +0.77pp**, z=2.70, **p=0.007**. Plan on the CI
  (+2.4% to +16.0% relative, log risk-ratio method), not the
  point estimate.
- **Money agrees.** Revenue per visitor PKR 243 → PKR 262
  (**+PKR 19.34**, 95% CI +0.59 to +38.08, Welch t p=0.043).
  AOV PKR 4,888 → PKR 4,842 is reported descriptively with **no
  p-value on purpose** — comparing buyers only breaks
  randomisation; revenue per assigned visitor is the randomised
  money metric.
- **Guardrails pass by non-inferiority** (whole CI inside the
  pre-set margin): refund rate 3.80% → 3.50% (−0.30pp, CI −1.50
  to +0.90, margin +1.5pp); page errors 0.79% → 0.92% (+0.13pp,
  CI −0.00 to +0.27, margin +0.5pp, p=0.057 — watch after
  rollout); mean latency 1,501ms → 1,566ms (**+65ms**, CI +58 to
  +72, margin +200ms). Latency really is worse (p<0.001) and
  still passes: significance is not the guardrail question, size
  against the margin is.
- **Segments, Holm-corrected.** Mobile +13.3% relative (4.53% →
  5.14%, Holm p=0.007) is the only segment that survives
  correction. New visitors +11.3% looks significant raw
  (p=0.025) and is not after correction (Holm p=0.075) — the
  exact false discovery correction exists to prevent. Desktop
  +1.6% (CI −0.52pp to +0.70pp) is **inconclusive, not "no
  effect"**, and the mobile-vs-desktop interaction test (p=0.16)
  does not prove the effects differ.
- **Peeking would have lied.** Cumulative lift read +17.1%
  relative at day 14 and settled at +9.0% by day 35 (weekly lift
  +13.2%, +21.0%, +3.8%, +2.0%, +5.9% — novelty plus noise).
  Simulation under a true null (20,000 experiments): checking
  daily and stopping at the first p<0.05 gives a **29.2%
  false-positive rate** (simulation at the design baseline
  4.8%, 1,025/arm/day; Monte-Carlo SE ~0.3pp), vs 4.9% for the
  single fixed-end look.
- **EXP-02 (banner) is broken, not negative.** 12,480 / 11,520
  assigned vs planned 50/50: chi-square 38.4, p<0.001 — a bot
  filter dropped treatment visitors. Its +0.22pp "effect"
  (p=0.440) is uninterpretable; correct output is fix and rerun.
- **EXP-03 (shipping threshold) is inconclusive, not "no
  effect".** Stopped at 1,850/1,830 per arm: +0.66pp, 95% CI
  −0.79pp to +2.10pp, p=0.375, power for a 10% MDE only ~10%
  (needed 31,413/arm). Both "ship, it trended up" and "kill, it
  wasn't significant" would invent certainty.
- **Decision: SHIP**, by the pre-registered rule (SRM pass +
  primary p<0.05 + CI excludes zero + guardrails inside margins
  — all four pass), with desktop and page-error monitoring after
  rollout.

## The method (plainly stated)

**Pre-register** hypothesis, primary metric, MDE, alpha, power,
sample size, run length and ship rule before launch
(`docs/experiment-design.md`). **SRM before effects**, every time.
**Primary** two-proportion z-test (pooled SE for z, unpooled for
the diff CI, log risk-ratio CI for relative lift); **secondary** revenue-per-visitor Welch t-test from sums
and sums of squares; **guardrails** as non-inferiority vs margins;
**segments** pre-registered and Holm-corrected, with an interaction
test before claiming effects differ; **fixed run length** (or a
sequential boundary — Bonferroni per-look alpha 0.0014, |z|>3.19,
is the simple conservative version). **Verify:**
`src/checks.py` recomputes everything from the raw CSVs and
cross-checks scipy, statsmodels, the SQLite views, the
LibreOffice-recalculated workbook, the PDF and this README.

**Input discipline:** aggregates are validated before any number
is computed — unknown arms/segments, duplicate keys, impossible
sums of squares, non-contiguous dates and mixed-in experiments
fail cleanly by name; identical re-landed rows are absorbed.

**Limits, stated upfront:** SAMPLE data, one fictional store,
aggregates (daily × arm × device × customer type) rather than
visitor-level rows — so no CUPED variance reduction or clustering
here; with pre-period visitor data CUPED would tighten the CI or
shorten the run. Normal approximations are accurate at these n and
cross-checked; very low baselines/tiny samples need exact or
Bayesian methods. One pre-registered primary metric; everything
else is labelled secondary/segment and corrected.

## What is inside

| File | What it does |
|---|---|
| `outputs/ab_test_workbook_SAMPLE.xlsx` | The deliverable: ReadMe + Sample_Size calculator (live) + Results (live z/t/p/CI/SRM) + Segments (live Holm) + Guardrails + Daily cumulative + Decision (mechanical rule) + Method |
| `outputs/ab_test_report_SAMPLE.pdf` | The deliverable: 5-page ship/no-ship memo — decision first, then design, SRM, primary, guardrails, segments, peeking, the two cautionary tests |
| `outputs/conversion_by_day.png` | Daily + 7-day rolling conversion by arm; cumulative diff with 95% CI (the peeking picture) |
| `outputs/segment_forest.png` / `power_curve.png` / `guardrails_srm.png` | Segment effects with CIs; design power curve; guardrails vs margins + SRM split |
| `outputs/results_SAMPLE.csv` | One row per metric tested: control, treatment, diff, CI, p, method |
| `outputs/segments_SAMPLE.csv` / `daily_SAMPLE.csv` | Segment effects (raw/Holm/Bonferroni p); daily + cumulative primary |
| `outputs/experiment_summary.json` | Machine-readable headline numbers — every other file reads it |
| `docs/experiment-design.md` | Pre-registration: hypothesis, MDE, power, margins, ship rule (dated before launch) |
| `docs/method.md` | Run-book: formulas, SRM, Holm, peeking, CUPED note, limits |
| `data/raw/*_SAMPLE.csv` + `data_manifest.json` | SAMPLE aggregates + design parameters (see `data/README.md`) |
| `data/processed/experiments.db` | Built database (SQLite — generated locally; NOT stored in the repo) |
| `data/schema.sql` | Aggregate DDL + arm/segment/daily views |
| `sql/analysis_queries.sql` | 8 queries over the views (rates, SRM inputs, segments, weekday, weekly) |
| `src/generate_data.py` | Makes the SAMPLE files (seed 48; NOT run on a real client) |
| `src/validate.py` | Shared input validation: exact columns, strict integers, governed segments, sums-of-squares consistency, duplicate handling — bad input fails cleanly, good DB preserved |
| `src/build_db.py` / `analysis.py` | Schema → validated load (temp DB, swap on success); design/SRM/tests/segments/peeking → summary JSON + CSVs |
| `src/build_charts.py` / `build_workbook.py` / `build_report.py` | 4 charts; workbook with live formulas; PDF memo |
| `src/recalc.py` | Recalculates the workbook in LibreOffice (headless) |
| `src/checks.py` | Verification suite — independent recompute incl. scipy/statsmodels + LibreOffice recalc |
| `src/run_all.py` | One-command rebuild + checks |
| `requirements.txt` | Pinned: `openpyxl==3.1.2`, `reportlab==5.0.1`, `matplotlib==3.8.4`, `numpy==1.26.4`, `scipy==1.12.0`, `statsmodels==0.15.0` (verified to install on Python 3.12 in a clean venv) |

## How it fits together

```
design doc (pre-registered) ──▶ daily aggregates ──▶ SRM check ──▶ primary + guardrails
        │                              │                                  │
        └── sample-size calc ──────────┘        segments (Holm) ──▶ ship rule ──▶ memo
```

## Rebuild

```
python3 src/run_all.py            # regenerates the SAMPLE data (seed 48)
python3 src/run_all.py --skip-generate   # client aggregates already in data/raw
```

Never run the default rebuild on real client data: the first step
regenerates the SAMPLE CSVs and would overwrite them.
