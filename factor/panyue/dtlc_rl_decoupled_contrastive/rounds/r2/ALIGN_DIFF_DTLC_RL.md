# ALIGN_DIFF_DTLC_RL — round r2

> Source: generated from standard backtest artifacts under `factor/panyue/dtlc_rl_decoupled_contrastive/rounds/r2/factors/DTLC_RL`.
> Leakage audit: `PASS`; entry_lag=1; benchmark=881001.WI.

## Terminal Anchors

| Anchor | Source | Expected | Actual | Diff | Status | Note |
|---|---|---:|---:|---:|---|---|
| RankIC | SPEC.8.2 / report table 10 p21 | 0.1250 | 0.0810 | -0.0440 | BELOW |  |
| ICIR | SPEC.8.2 / report table 10 p21 | 4.3800 | 2.3812 | -1.9988 | BELOW |  |
| Top10 annualized return | SPEC.8.2 / report table 10 p21 | +34.77% | +17.59% | -17.18% | BELOW |  |
| Annual volatility | SPEC.8.2 / report table 10 p21 | +25.41% | +26.07% | +0.66% | PASS |  |
| IR / Sharpe | SPEC.8.2 / report table 10 p21 | 1.3700 | 0.7530 | -0.6170 | BELOW |  |
| Max drawdown | SPEC.8.2 / report table 10 p21 | -40.65% | -43.91% | -3.26% | PASS |  |
| Monthly turnover | SPEC.8.2 / report table 10 p21 | 0.7100 | NA | NA | UNMATCHED | standard artifacts do not expose turnover |

## Intermediate Anchors

| Anchor | Source | Expected | Actual | Diff | Status | Note |
|---|---|---:|---:|---:|---|---|
| A1 RL yearly excess 2019 | SPEC.8.3 / report table 11 p23 | +6.29% | -1.15% | -7.44% | PASS |  |
| A1 RL yearly excess 2020 | SPEC.8.3 / report table 11 p23 | +17.32% | -11.40% | -28.72% | BELOW |  |
| A1 RL yearly excess 2021 | SPEC.8.3 / report table 11 p23 | +40.85% | +9.95% | -30.90% | BELOW |  |
| A1 RL yearly excess 2022 | SPEC.8.3 / report table 11 p23 | +31.04% | +13.33% | -17.71% | BELOW |  |
| A1 RL yearly excess 2023 | SPEC.8.3 / report table 11 p23 | +23.80% | +30.14% | +6.34% | PASS |  |
| A1 RL yearly excess 2024 | SPEC.8.3 / report table 11 p23 | +3.23% | -7.62% | -10.85% | BELOW |  |
| A1 RL yearly excess 2025 | SPEC.8.3 / report table 11 p23 | +23.64% | +17.68% | -5.96% | PASS |  |
| A6 PPO annualized return gain vs Linear | SPEC.8.3 / report table 10 p21 | +1.82% | +0.29% | -1.53% | PASS |  |
| A6 PPO IC gain vs Linear | SPEC.8.3 / report table 10 p21 | +0.11% | -0.63% | -0.74% | PASS | report says PPO mainly improves portfolio return; IC gain is tiny |

## Chart Artifacts

- long_nav: `factor/panyue/dtlc_rl_decoupled_contrastive/rounds/r2/factors/DTLC_RL/charts/long_nav.png`
- groups_nav: `factor/panyue/dtlc_rl_decoupled_contrastive/rounds/r2/factors/DTLC_RL/charts/groups_nav.png`
- cumulative_ic: `factor/panyue/dtlc_rl_decoupled_contrastive/rounds/r2/factors/DTLC_RL/charts/cumulative_ic.png`

## Decision

BELOW: DTLC_RL is below anchor on RankIC, ICIR, Top10 annualized return, IR / Sharpe. Treat as active research gap.
