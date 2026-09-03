# ALIGN_DIFF_THETA_RESMLP — round r2

> Source: generated from standard backtest artifacts under `factor/panyue/dtlc_rl_decoupled_contrastive/rounds/r2/factors/THETA_RESMLP`.
> Leakage audit: `PASS`; entry_lag=1; benchmark=881001.WI.

## Terminal Anchors

| Anchor | Source | Expected | Actual | Diff | Status | Note |
|---|---|---:|---:|---:|---|---|
| RankIC | SPEC.8.2 / report table 7 p17 | 0.0485 | 0.0504 | 0.0019 | PASS |  |
| ICIR | SPEC.8.2 / report table 7 p17 | 1.8700 | 1.3269 | -0.5431 | BELOW |  |
| Top10 annualized return | SPEC.8.2 / report table 7 p17 | +23.88% | +16.39% | -7.49% | PASS |  |
| Annual volatility | SPEC.8.2 / report table 7 p17 | +23.96% | +22.30% | -1.66% | PASS |  |
| IR / Sharpe | SPEC.8.2 / report table 7 p17 | 0.9900 | 0.7924 | -0.1976 | PASS |  |
| Max drawdown | SPEC.8.2 / report table 7 p17 | -37.41% | -32.68% | +4.73% | PASS |  |
| Monthly turnover | SPEC.8.2 / report table 7 p17 | 0.4100 | NA | NA | UNMATCHED | standard artifacts do not expose turnover |

## Intermediate Anchors

| Anchor | Source | Expected | Actual | Diff | Status | Note |
|---|---|---:|---:|---:|---|---|
| A4 Barra/subspace correlation | SPEC.8.3 / report figures 13/15/19 | NA | NA | NA | UNMATCHED | barra_correlation.parquet has no columns because params.json barra_fields=[] |

## Chart Artifacts

- long_nav: `factor/panyue/dtlc_rl_decoupled_contrastive/rounds/r2/factors/THETA_RESMLP/charts/long_nav.png`
- groups_nav: `factor/panyue/dtlc_rl_decoupled_contrastive/rounds/r2/factors/THETA_RESMLP/charts/groups_nav.png`
- cumulative_ic: `factor/panyue/dtlc_rl_decoupled_contrastive/rounds/r2/factors/THETA_RESMLP/charts/cumulative_ic.png`

## Decision

BELOW: THETA_RESMLP is below anchor on ICIR. Treat as active research gap.
