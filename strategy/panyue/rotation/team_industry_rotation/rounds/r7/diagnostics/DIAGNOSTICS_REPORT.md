# TEAM diagnostics report

- generated_round: r7
- end_date: 2026-05-22
- note: diagnostics use matrix data and existing round artifacts; they do not change strategy rules.

## Strategy excess

| strategy_code | annualized_return | benchmark_ann | annualized_excess | excess_maxdd | IR |
|---|---:|---:|---:|---:|---:|
| TEAM_FUND_LEADING_INDUSTRY_V1 | 5.18% | 9.07% | -3.57% | -42.48% | -0.3515 |
| TEAM_HIGH_PROSPERITY_TREND_CROWD_V1 | 14.10% | 7.83% | 5.82% | -25.20% | 0.7090 |
| TEAM_TREND_CROWD_FUNDAMENTAL_V1 | 15.43% | 7.83% | 7.05% | -16.64% | 0.6476 |

## Factor long-short

| anchor | diagnostic | long_ann | long_excess | short_ann | long_short_ann |
|---|---|---:|---:|---:|---:|
| A1 | diagnostic_trend | 11.68% | 3.57% | 1.57% | 9.27% |
| A2 | diagnostic_crowd | 7.44% | -0.36% | 3.20% | 1.75% |
| A3 | diagnostic_2d | 14.82% | 6.49% | 4.02% | 9.43% |

## Core factor IC

| factor | alpha_rank_ic | IC t | hit_rate | raw_rank_ic |
|---|---:|---:|---:|---:|
| trend | 0.0429 | 1.64 | 59.06% | 0.0429 |
| crowd_alpha | 0.0184 | 0.85 | 53.80% | -0.0184 |
| two_dim | 0.0511 | 2.33 | 60.82% | 0.0511 |
| financial | 0.0271 | 1.55 | 50.88% | 0.0271 |
| composite | 0.0471 | 2.64 | 55.56% | 0.0471 |
| fund | -0.0026 | -0.16 | 52.05% | -0.0026 |

## Crowd component diagnostics

| component | long_ann | long_excess | short_ann | long_short_ann | alpha_rank_ic | IC t | hit_rate |
|---|---:|---:|---:|---:|---:|---:|---:|
| turnover_stock_z | 6.56% | 1.06% | 1.29% | 2.72% | 0.0404 | 1.49 | 61.86% |
| vol_index_z | 2.79% | -2.59% | 4.46% | -4.08% | 0.0009 | 0.03 | 47.92% |
| vol_stock_z | 0.94% | -3.67% | -2.82% | 1.64% | 0.0324 | 1.24 | 57.58% |
| beta_index_z | -0.10% | -5.33% | 5.73% | -7.88% | -0.0120 | -0.40 | 47.92% |
| beta_stock_calc_z | 3.58% | -1.15% | 3.48% | -2.05% | 0.0094 | 0.36 | 45.45% |
| beta_barra_z | -0.13% | -4.69% | 3.73% | -5.44% | -0.0236 | -0.80 | 45.45% |
| crowd_strategy_panel | 7.44% | -0.36% | 3.20% | 1.75% | 0.0184 | 0.85 | 53.80% |
| crowd_stock_vol_beta | 7.44% | -0.36% | 3.20% | 1.75% | 0.0184 | 0.85 | 53.80% |
| crowd_stock_vol_barra_beta | 4.97% | -0.45% | -5.65% | 8.66% | 0.0430 | 1.57 | 59.79% |

## Fund top3-bottom3

| window | long_ann | long_excess | short_ann | long_short_ann | long_short_maxdd |
|---|---:|---:|---:|---:|---:|
| 2013_since | 4.33% | -4.38% | 10.22% | -7.07% | -64.55% |
| 2016_since | -0.51% | -2.47% | 2.08% | -3.70% | -51.36% |
| 2023_since | -4.58% | -12.58% | 0.68% | -6.42% | -29.30% |

## P36 rank summary

| field | MAE | Spearman | n |
|---|---:|---:|---:|
| composite | 5.9286 | 0.5326 | 28 |
| crowd | 3.9286 | 0.7833 | 28 |
| financial | 7.5357 | 0.3354 | 28 |
| fund | 13.2143 | -0.8079 | 28 |
| trend | 1.7857 | 0.9622 | 28 |
