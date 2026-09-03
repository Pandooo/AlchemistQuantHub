# ALIGN_DIFF_ALPHA_TRANSFORMER — round r2_alpha_posenc_pinn80_breadfix

> Source: generated from standard backtest artifacts under `factor/panyue/dtlc_rl_decoupled_contrastive/rounds/r2_alpha_posenc_pinn80_breadfix/factors/ALPHA_TRANSFORMER`.
> Leakage audit: `PASS`; entry_lag=1; benchmark=881001.WI.

## Terminal Anchors

| Anchor | Source | Expected | Actual | Diff | Status | Note |
|---|---|---:|---:|---:|---|---|
| RankIC | SPEC.8.2 / report table 4 p14 | 0.1137 | 0.0232 | -0.0905 | BELOW |  |
| ICIR | SPEC.8.2 / report table 4 p14 | 4.1900 | 0.9875 | -3.2025 | BELOW |  |
| Top10 annualized return | SPEC.8.2 / report table 4 p14 | +32.66% | +5.18% | -27.48% | BELOW |  |
| Annual volatility | SPEC.8.2 / report table 4 p14 | +23.04% | +22.61% | -0.43% | PASS |  |
| IR / Sharpe | SPEC.8.2 / report table 4 p14 | 1.4200 | 0.3372 | -1.0828 | BELOW |  |
| Max drawdown | SPEC.8.2 / report table 4 p14 | -27.59% | -37.19% | -9.60% | BELOW |  |
| Monthly turnover | SPEC.8.2 / report table 4 p14 | 0.8300 | NA | NA | UNMATCHED | standard artifacts do not expose turnover |

## Intermediate Anchors

| Anchor | Source | Expected | Actual | Diff | Status | Note |
|---|---|---:|---:|---:|---|---|
| A3 Barra/beta correlation | SPEC.8.3 / report figures 13/15/19 | NA | NA | NA | UNMATCHED | barra_correlation.parquet has no columns because params.json barra_fields=[] |

## Chart Artifacts

- long_nav: `factor/panyue/dtlc_rl_decoupled_contrastive/rounds/r2_alpha_posenc_pinn80_breadfix/factors/ALPHA_TRANSFORMER/charts/long_nav.png`
- groups_nav: `factor/panyue/dtlc_rl_decoupled_contrastive/rounds/r2_alpha_posenc_pinn80_breadfix/factors/ALPHA_TRANSFORMER/charts/groups_nav.png`
- cumulative_ic: `factor/panyue/dtlc_rl_decoupled_contrastive/rounds/r2_alpha_posenc_pinn80_breadfix/factors/ALPHA_TRANSFORMER/charts/cumulative_ic.png`

## Decision

BELOW: ALPHA_TRANSFORMER is below anchor on RankIC, ICIR, Top10 annualized return, IR / Sharpe. Treat as active research gap.
