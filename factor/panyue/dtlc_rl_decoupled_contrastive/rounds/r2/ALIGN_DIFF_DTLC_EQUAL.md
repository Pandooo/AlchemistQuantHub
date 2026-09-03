# ALIGN_DIFF_DTLC_EQUAL — round r2

> Source: generated from standard backtest artifacts under `factor/panyue/dtlc_rl_decoupled_contrastive/rounds/r2/factors/DTLC_EQUAL`.
> Leakage audit: `PASS`; entry_lag=1; benchmark=881001.WI.

## Terminal Anchors

| Anchor | Source | Expected | Actual | Diff | Status | Note |
|---|---|---:|---:|---:|---|---|
| RankIC | SPEC.8.2 / report table 8 p18 | 0.1202 | 0.0876 | -0.0326 | BELOW |  |
| ICIR | SPEC.8.2 / report table 8 p18 | 4.0600 | 3.0613 | -0.9987 | BELOW |  |
| Top10 annualized return | SPEC.8.2 / report table 8 p18 | +32.46% | +16.56% | -15.90% | BELOW |  |
| Annual volatility | SPEC.8.2 / report table 8 p18 | +25.29% | +23.11% | -2.18% | PASS |  |
| IR / Sharpe | SPEC.8.2 / report table 8 p18 | 1.2800 | 0.7793 | -0.5007 | BELOW |  |
| Max drawdown | SPEC.8.2 / report table 8 p18 | -40.65% | -33.93% | +6.72% | PASS |  |
| Monthly turnover | SPEC.8.2 / report table 8 p18 | 0.7100 | NA | NA | UNMATCHED | standard artifacts do not expose turnover |

## Intermediate Anchors

| Anchor | Source | Expected | Actual | Diff | Status | Note |
|---|---|---:|---:|---:|---|---|
| none | — | NA | NA | NA | UNMATCHED | no SPEC.8.3 factor-specific intermediate anchor |

## Chart Artifacts

- long_nav: `factor/panyue/dtlc_rl_decoupled_contrastive/rounds/r2/factors/DTLC_EQUAL/charts/long_nav.png`
- groups_nav: `factor/panyue/dtlc_rl_decoupled_contrastive/rounds/r2/factors/DTLC_EQUAL/charts/groups_nav.png`
- cumulative_ic: `factor/panyue/dtlc_rl_decoupled_contrastive/rounds/r2/factors/DTLC_EQUAL/charts/cumulative_ic.png`

## Decision

BELOW: DTLC_EQUAL is below anchor on RankIC, ICIR, Top10 annualized return, IR / Sharpe. Treat as active research gap.
