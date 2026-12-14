# P48 — Package Note (Fiverr-ready)

**Gig title:** I will tell you if your A/B test actually worked — design, power, SRM check, significance with confidence intervals, and a ship/no-ship memo

**What the client gets:** an experiment analysed end-to-end instead
of a screenshot of a p-value: a pre-registered design (hypothesis,
primary metric, MDE, alpha, power, sample size, run length, ship
rule written before launch); a sample-ratio-mismatch (SRM) check
that catches broken assignment before anyone interprets an effect;
the primary result as effect size + 95% CI + p-value (never p
alone); revenue-per-visitor as the randomised money metric (AOV
kept descriptive, because comparing buyers only breaks
randomisation); guardrails judged by non-inferiority against
pre-set margins; segment analysis with Holm correction and an
interaction test, so "works on mobile, not desktop" is proven or
labelled inconclusive; a peeking/sequential-looks warning with
numbers; and a mechanical ship/no-ship decision from the
pre-registered rule. Delivered as a live-formula Excel workbook
(sample-size calculator included), a PDF decision memo, charts,
and CSVs.

**Honest note (in the repo, stated plainly):** this is a sample
delivery on synthetic data — Hazara Bazaar Online, a fictional
store, 71,985 assigned visitors over 35 days, with the traps
planted on purpose (mobile-driven effect, novelty-inflated early
reads, one broken-assignment test, one underpowered test). The
skill and the method are real, the business is not. The sample
proves the method works: conversion 4.97% → 5.41% (+9.0% relative,
95% CI +0.12pp to +0.77pp, +2.4% to +16.0% relative, p=0.007),
SRM p=0.631, guardrails
inside margins, decision SHIP — while the broken test (52/48
split, chi-square 38.4) is caught and refused, and the
underpowered test is honestly labelled inconclusive with the
required n (31,413/arm) instead of a fake verdict. Every headline
is independently recomputed (scipy + statsmodels cross-checks,
LibreOffice workbook recalculation).

## Tiers (Hashir's band)

| Tier | Price | Delivery | Includes |
|---|---|---|---|
| Basic | $20 | 2 days | Analysis of one finished test from their counts/exports: SRM check, primary effect + CI + p, guardrail read, ship/no-ship verdict against a stated rule, Excel workbook with live formulas |
| Standard | $65 | 4 days | Everything in Basic + full design for the next test (MDE/power/sample-size calculator, run length, pre-registration doc), secondary metrics (revenue per visitor), segment analysis with Holm correction, 3+ charts, PDF ship/no-ship memo |
| Premium | $140 | 6 days | Everything in Standard + peeking/sequential-monitoring plan, interaction tests, a second experiment analysed (or a broken/underpowered test diagnosed with rerun design), Python + SQL pipeline they can rerun, and 1 revision round |

**What's NOT included:** running the experiment inside their
testing tool (optimizely/VWO/GA setup is their step or a follow-on
order); visitor-level CUPED/variance-reduction modelling unless
they share pre-period visitor data (quoted after seeing the data);
Bayesian re-analysis of a test designed as frequentist (or vice
versa) to hunt for a preferred answer — the framework is agreed
before results are seen; guaranteeing a significant result — an
honest "inconclusive, here is the n you needed" is a possible and
correct deliverable.

**Delivery time note:** counts from the day the client shares the
experiment export (assigned/conversions by arm, ideally daily and
by segment, plus revenue and guardrail fields) and the test's
setup details (planned split, start/end, what changed) — not from
order placement. If assignment data cannot be produced, the SRM
check cannot run and that limit is stated in the memo, not hidden.

**Proof this service works:** this repo's SAMPLE — a complete
design-to-decision cycle (32,607/arm required, 35 fixed days),
a shipped effect with its full CI, a segment trap caught by Holm
correction (raw p=0.025 → Holm p=0.075), a peeking simulation
(29.2% false positives under daily stopping, simulated at the
design baseline), a broken test
refused on SRM, an underpowered test labelled inconclusive with
its required sample size, and a verification suite that recomputes
every number three independent ways.
