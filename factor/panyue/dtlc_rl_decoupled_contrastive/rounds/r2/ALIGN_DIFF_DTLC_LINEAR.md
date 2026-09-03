# ALIGN_DIFF_DTLC_LINEAR — round r2

> Source: generated from standard backtest artifacts under `factor/panyue/dtlc_rl_decoupled_contrastive/rounds/r2/factors/DTLC_LINEAR`.
> Leakage audit: `PASS`; entry_lag=1; benchmark=881001.WI.

## Terminal Anchors

| Anchor | Source | Expected | Actual | Diff | Status | Note |
|---|---|---:|---:|---:|---|---|
| RankIC | SPEC.8.2 / report table 8 p18 | 0.1239 | 0.0873 | -0.0366 | BELOW |  |
| ICIR | SPEC.8.2 / report table 8 p18 | 4.2500 | 3.5759 | -0.6741 | BELOW |  |
| Top10 annualized return | SPEC.8.2 / report table 8 p18 | +32.95% | +17.30% | -15.65% | BELOW |  |
| Annual volatility | SPEC.8.2 / report table 8 p18 | +24.39% | +23.23% | -1.16% | PASS |  |
| IR / Sharpe | SPEC.8.2 / report table 8 p18 | 1.3500 | 0.8036 | -0.5464 | BELOW |  |
| Max drawdown | SPEC.8.2 / report table 8 p18 | -35.94% | -30.19% | +5.75% | PASS |  |
| Monthly turnover | SPEC.8.2 / report table 8 p18 | 0.7600 | NA | NA | UNMATCHED | standard artifacts do not expose turnover |

## Intermediate Anchors

| Anchor | Source | Expected | Actual | Diff | Status | Note |
|---|---|---:|---:|---:|---|---|
| A5 fusion IC gain vs best single subspace | SPEC.8.3 / report table 8 p18 | +1.02% | +1.92% | +0.90% | PASS | linear_ic=0.0873, best_single=0.0681 |

## Chart Artifacts

- long_nav: `factor/panyue/dtlc_rl_decoupled_contrastive/rounds/r2/factors/DTLC_LINEAR/charts/long_nav.png`
- groups_nav: `factor/panyue/dtlc_rl_decoupled_contrastive/rounds/r2/factors/DTLC_LINEAR/charts/groups_nav.png`
- cumulative_ic: `factor/panyue/dtlc_rl_decoupled_contrastive/rounds/r2/factors/DTLC_LINEAR/charts/cumulative_ic.png`

## Decision

BELOW: DTLC_LINEAR is below anchor on RankIC, ICIR, Top10 annualized return, IR / Sharpe. Treat as active research gap.
