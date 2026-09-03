# TEAM diagnostics report

- generated_round: r4
- end_date: 2026-05-22
- note: diagnostics use matrix data and existing round artifacts; they do not change strategy rules.

## Strategy excess

| strategy_code | annualized_return | benchmark_ann | annualized_excess | excess_maxdd | IR |
|---|---:|---:|---:|---:|---:|
| TEAM_FUND_LEADING_INDUSTRY_V1 | 4.74% | 9.07% | -3.97% | -43.10% | -0.3681 |
| TEAM_HIGH_PROSPERITY_TREND_CROWD_V1 | 11.90% | 7.83% | 3.78% | -25.68% | 0.4402 |
| TEAM_TREND_CROWD_FUNDAMENTAL_V1 | 10.07% | 7.83% | 2.08% | -31.56% | 0.1668 |

## Factor long-short

| anchor | diagnostic | long_ann | long_excess | short_ann | long_short_ann |
|---|---|---:|---:|---:|---:|
| A1 | diagnostic_trend | 11.68% | 3.57% | 1.57% | 9.27% |
| A2 | diagnostic_crowd | 6.64% | -1.10% | 5.87% | -2.18% |
| A3 | diagnostic_2d | 12.25% | 4.11% | 1.50% | 9.26% |

## Core factor IC

| factor | alpha_rank_ic | IC t | hit_rate | raw_rank_ic |
|---|---:|---:|---:|---:|
| trend | 0.0429 | 1.64 | 59.06% | 0.0429 |
| crowd_alpha | 0.0089 | 0.39 | 50.88% | -0.0089 |
| two_dim | 0.0538 | 2.38 | 57.89% | 0.0538 |
| financial | 0.0271 | 1.55 | 50.88% | 0.0271 |
| composite | 0.0471 | 2.64 | 55.56% | 0.0471 |
| fund | -0.0011 | -0.06 | 47.95% | -0.0011 |

## Crowd component diagnostics

| component | long_ann | long_excess | short_ann | long_short_ann | alpha_rank_ic | IC t | hit_rate |
|---|---:|---:|---:|---:|---:|---:|---:|
| turnover_stock_z | 6.56% | 1.06% | 1.29% | 2.72% | 0.0404 | 1.49 | 61.86% |
| vol_index_z | 2.79% | -2.59% | 4.46% | -4.08% | 0.0009 | 0.03 | 47.92% |
| vol_stock_z | 0.94% | -3.67% | -2.82% | 1.64% | 0.0324 | 1.24 | 57.58% |
| beta_index_z | -0.10% | -5.33% | 5.73% | -7.88% | -0.0120 | -0.40 | 47.92% |
| beta_stock_calc_z | 3.58% | -1.15% | 3.48% | -2.05% | 0.0094 | 0.36 | 45.45% |
| beta_barra_z | -0.13% | -4.69% | 3.73% | -5.44% | -0.0236 | -0.80 | 45.45% |
| crowd_strategy_panel | 6.64% | -1.10% | 5.87% | -2.18% | 0.0089 | 0.39 | 50.88% |
| crowd_stock_vol_beta | 5.70% | 0.25% | -2.30% | 5.45% | 0.0340 | 1.23 | 54.64% |
| crowd_stock_vol_barra_beta | 4.97% | -0.45% | -5.65% | 8.66% | 0.0430 | 1.57 | 59.79% |

## Fund top3-bottom3

| window | long_ann | long_excess | short_ann | long_short_ann | long_short_maxdd |
|---|---:|---:|---:|---:|---:|
| 2013_since | 5.13% | -3.64% | 8.65% | -4.77% | -56.17% |
| 2016_since | 0.19% | -1.78% | 1.75% | -2.68% | -51.17% |
| 2023_since | 1.06% | -7.42% | 2.96% | -3.06% | -23.92% |

## P36 rank summary

| field | MAE | Spearman | n |
|---|---:|---:|---:|
| composite | 5.9286 | 0.5326 | 28 |
| crowd | 4.1429 | 0.7553 | 28 |
| financial | 7.5357 | 0.3354 | 28 |
| fund | 13.1429 | -0.8139 | 28 |
| trend | 1.7857 | 0.9622 | 28 |
