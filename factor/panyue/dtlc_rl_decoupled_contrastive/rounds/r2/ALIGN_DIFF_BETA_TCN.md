# ALIGN_DIFF_BETA_TCN — round r2

> Source: generated from standard backtest artifacts under `factor/panyue/dtlc_rl_decoupled_contrastive/rounds/r2/factors/BETA_TCN`.
> Leakage audit: `PASS`; entry_lag=1; benchmark=881001.WI.

## Terminal Anchors

| Anchor | Source | Expected | Actual | Diff | Status | Note |
|---|---|---:|---:|---:|---|---|
| RankIC | SPEC.8.2 / report table 2 p12 | 0.0969 | 0.0681 | -0.0288 | BELOW |  |
| ICIR | SPEC.8.2 / report table 2 p12 | 3.7300 | 2.2929 | -1.4371 | BELOW |  |
| Top10 annualized return | SPEC.8.2 / report table 2 p12 | +27.73% | +16.44% | -11.29% | BELOW |  |
| Annual volatility | SPEC.8.2 / report table 2 p12 | +27.19% | +25.06% | -2.13% | PASS |  |
| IR / Sharpe | SPEC.8.2 / report table 2 p12 | 1.0200 | 0.7335 | -0.2865 | PASS |  |
| Max drawdown | SPEC.8.2 / report table 2 p12 | -45.80% | -38.91% | +6.89% | PASS |  |
| Monthly turnover | SPEC.8.2 / report table 2 p12 | 0.7900 | NA | NA | UNMATCHED | standard artifacts do not expose turnover |

## Intermediate Anchors

| Anchor | Source | Expected | Actual | Diff | Status | Note |
|---|---|---:|---:|---:|---|---|
| A2 Barra correlation | SPEC.8.3 / report figures 13/15/19 | NA | NA | NA | UNMATCHED | barra_correlation.parquet has no columns because params.json barra_fields=[] |

## Chart Artifacts

- long_nav: `factor/panyue/dtlc_rl_decoupled_contrastive/rounds/r2/factors/BETA_TCN/charts/long_nav.png`
- groups_nav: `factor/panyue/dtlc_rl_decoupled_contrastive/rounds/r2/factors/BETA_TCN/charts/groups_nav.png`
- cumulative_ic: `factor/panyue/dtlc_rl_decoupled_contrastive/rounds/r2/factors/BETA_TCN/charts/cumulative_ic.png`

## Decision

BELOW: BETA_TCN is below anchor on RankIC, ICIR, Top10 annualized return. Treat as active research gap.
