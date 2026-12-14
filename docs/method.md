# P48 Method — A/B test & experiment analysis (run-book)

SAMPLE business: Hazara Bazaar Online, Abbottabad (fictional).
The rules below are the deliverable; the numbers prove they work.

## The order of operations (never rearranged)

1. **Design before data.** Hypothesis, primary metric, MDE, alpha,
   power, sample size, run length, guardrail margins, segments and
   ship rule are written and dated before launch
   (`docs/experiment-design.md`). The MDE is a business decision:
   at a 4.8% baseline, 5% relative needs 127,487/arm, 10% needs
   32,607/arm, 15% needs 14,818/arm.
2. **SRM before effects.** Chi-square test of observed vs planned
   split. p < 0.001 ⇒ assignment is broken (EXP-02: 52/48,
   chi2=38.4, p<0.001). Stop, fix, rerun from zero. Never adjust
   a broken test into a result — the selection mechanism is
   unknown, so no correction is defensible.
3. **Primary with a CI.** Two-proportion z-test: pooled SE for
   the z statistic, unpooled SE for the 95% CI. Report diff in
   percentage points AND relative lift, always with the CI. The
   CI is the planning number; the point estimate is the middle
   of a range, not a promise.
4. **Money per assigned visitor.** Revenue/visitor by Welch
   t-test (here from sums and sums of squares in the aggregates —
   exact, no raw rows needed). AOV is descriptive only: it
   conditions on a post-treatment event (buying), so its
   "difference" mixes effect with selection.
5. **Guardrails by non-inferiority.** Pass = whole CI inside the
   pre-set margin. Significant-but-tiny (latency +65ms,
   p<0.001, margin +200ms) passes; non-significant-but-possibly-
   large fails. Significance answers the wrong question here.
6. **Segments corrected, interactions tested.** Pre-registered
   cuts only, Holm step-down across the family (Bonferroni shown
   alongside; Holm is uniformly more powerful). "Significant in
   one segment, not in the other" does not prove effects differ —
   test the difference of differences (here mobile-vs-desktop
   interaction p=0.16, so no desktop-specific claim).
7. **Fixed run length.** Daily peeking with stop-at-p<0.05
   inflates false positives from ~5% to 29.2% over 35 looks
   (20,000-simulation estimate under the null at the design
   baseline 4.8% and 1,025 visitors/arm/day, seed 48;
   Monte-Carlo SE ~0.3pp, so read it as ~29%, not an exact rate). If
   interim looks are unavoidable, pre-commit a sequential
   boundary: Bonferroni per-look alpha 0.05/35 = 0.0014
   (|z| > 3.19) is the simple conservative version; alpha-spending
   (O'Brien–Fleming style) boundaries are less wasteful and are
   the Premium-tier option. Whole-week runs neutralise weekday
   mix; early-week reads carry novelty/primacy effects and are
   reported, not acted on.
8. **Inconclusive is an answer.** A CI straddling both worthwhile
   gain and real loss (EXP-03: +0.66pp, CI −0.79 to +2.10pp,
   ~10% power) means "we don't know". The deliverable then is
   the CI, the achieved power, and the required n — not a
   verdict dressed up from a trend.

## Formulas

- Sample size (per arm, equal allocation):
  `n = [z_a*sqrt(2*pbar*(1-pbar)) + z_b*sqrt(p1*(1-p1)+p2*(1-p2))]^2
  / (p2-p1)^2`, p2 = p1(1+MDE), pbar = (p1+p2)/2.
- Two-proportion z: `z = (p_t - p_c) / sqrt(p_pool(1-p_pool)
  (1/n_c + 1/n_t))`; diff CI uses unpooled SE
  `sqrt(p_c(1-p_c)/n_c + p_t(1-p_t)/n_t)`; relative-lift CI uses
  the log risk ratio, SE `sqrt((1-p_c)/x_c + (1-p_t)/x_t)` —
  dividing the diff CI by the observed control rate understates
  the upper bound and is not used.
- Power is two-sided: both rejection tails count. (Omitting the
  wrong-direction tail understates power at small lifts, e.g.
  8.2% instead of 8.8% at a true 2% lift in this design.)
- Welch t from sufficient statistics: mean = sum/n,
  var = (sumsq − n*mean²)/(n−1), SE = sqrt(var_c/n_c + var_t/n_t),
  Welch–Satterthwaite df.
- SRM: chi-square goodness-of-fit vs planned shares, df=1.
- Holm: sort raw p ascending; adjusted p(i) = max over j≤i of
  (m−j+1)*p(j), capped at 1.

## Variance reduction (CUPED) — noted, not faked

With visitor-level pre-period data, CUPED (regressing the outcome
on a pre-experiment covariate and analysing residuals) typically
cuts variance 20–50% on revenue metrics, i.e. a tighter CI or a
shorter run for the same power. This pack's aggregates cannot do
it — there is no per-visitor pre-period covariate — so it is
stated as the upgrade path when a client shares visitor-level
data, not simulated into existence.

## Assumptions and limits

- Normal approximations throughout; accurate at these sample
  sizes and cross-checked against scipy (`chi2_contingency`,
  `ttest_ind_from_stats`, `chisquare`) and statsmodels
  (`proportions_ztest`, `NormalIndPower`) in `src/checks.py`.
  Very low baselines (<0.5%) or tiny samples need exact/Bayesian
  methods — agreed before results, not after.
- Independence: visitor-level randomisation, one row per visitor
  in the aggregates' counts. Clustered assignment (e.g. by store
  or household) needs cluster-robust SEs.
- One pre-registered primary metric. Secondary/segment reads are
  labelled and corrected; unregistered cuts are hypotheses, not
  findings.
- SAMPLE synthetic data throughout; planted truth is recorded in
  `data/raw/data_manifest.json` for transparency and is never read
  by the analysis.

## Rebuild / verify

```
python3 src/run_all.py   # generate SAMPLE → db → analysis → charts →
                         # workbook → LibreOffice recalc → PDF → checks
python3 src/run_all.py --skip-generate   # client data already in data/raw
```

Inputs are validated before anything is computed or written
(`src/validate.py`): exact columns, strict integers, governed
arm/device/customer values, contiguous dates with matching
weekdays, count ordering, and sums-of-squares consistency
(`sumsq >= sum^2/n`). Identical re-landed rows are absorbed;
conflicting duplicates and unknown segment values fail cleanly by
name. The database is built in a temp file and swapped in only on
success, so bad input never destroys a good DB.

Checks recompute every headline from the raw CSVs, verify the
workbook's live formulas after LibreOffice recalculation (zero
error cells), and confirm the PDF/README carry the exact numbers.
