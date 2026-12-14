# EXP-01 — Pre-registration (written 2026-10-02, before launch)

SAMPLE design document for a fictional store (Hazara Bazaar Online,
Abbottabad). On a real engagement this file is dated, shared with
the client, and frozen before the test starts. Anything changed
after launch is appended as a dated amendment with a reason —
never edited silently.

## Hypothesis

A one-page checkout (treatment) increases visitor-to-order
conversion versus the current three-step checkout (control),
because fewer steps mean fewer abandonment points, especially on
mobile.

## Design

| Item | Value |
|---|---|
| Randomisation unit | visitor (sticky assignment) |
| Allocation | 50/50 |
| Primary metric | conversion rate = orders / assigned visitors |
| Baseline (prior 4 weeks) | 4.8% |
| Minimum detectable effect | 10% relative (+0.48pp) — smallest lift worth shipping |
| Alpha | 0.05, two-sided |
| Power | 80% |
| Required n | 32,607 per arm (65,214 total) |
| Expected traffic | ~2,050 eligible visitors/day |
| Run length | **35 days fixed** (2026-10-05 → 2026-11-08, 5 full Mon–Sun weeks) |
| Stopping rule | fixed end date; no peeking-and-stopping |

Sample-size formula (equal allocation, normal approximation):

```
p2 = p1(1+MDE),  pbar = (p1+p2)/2
n/arm = [ z(1-alpha/2)*sqrt(2*pbar*(1-pbar))
        + z(power)*sqrt(p1*(1-p1) + p2*(1-p2)) ]^2 / (p2-p1)^2
```

## Secondary and guardrail metrics

- Secondary: revenue per assigned visitor (PKR). AOV is
  descriptive only — it conditions on buying, which the treatment
  changes.
- Guardrails (non-inferiority margins on the 95% CI upper bound):
  refund rate +1.5pp (of orders), page error rate +0.5pp,
  mean latency +200ms.

## Pre-registered segments

Device (mobile / desktop) and customer type (new / returning) —
4 tests, Holm-corrected. No other cuts will be claimed; anything
else spotted in the data is a hypothesis for a future test.

## Ship rule (mechanical, agreed before launch)

Ship only if **all** hold at the fixed end date (relative-lift
CIs in this pack use the log risk-ratio method):

1. SRM check passes (chi-square p > 0.001 vs the planned split).
2. Primary p < 0.05 (two-proportion z-test).
3. Primary 95% CI excludes zero (lower bound > 0).
4. Every guardrail CI sits inside its margin.

Segments and secondary metrics inform rollout and monitoring;
they do not override the rule. If the CI straddles zero, the
verdict is inconclusive — report the CI and the n that would
have been needed, do not extend the test until it turns
significant.
