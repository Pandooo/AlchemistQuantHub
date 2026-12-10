# TEAM diagnostics report

- generated_round: r2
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

## Fund top3-bottom3

| window | long_ann | long_excess | short_ann | long_short_ann | long_short_maxdd |
|---|---:|---:|---:|---:|---:|
| 2013_since | 5.13% | -3.64% | 8.05% | -4.23% | -56.17% |
| 2016_since | 0.19% | -1.78% | 1.03% | -1.97% | -51.17% |
| 2023_since | 1.06% | -7.42% | 0.75% | -0.85% | -21.08% |

## P36 rank summary

| field | MAE | Spearman | n |
|---|---:|---:|---:|
| composite | 5.9286 | 0.5326 | 28 |
| crowd | 4.1429 | 0.7553 | 28 |
| financial | 7.5357 | 0.3354 | 28 |
| fund | 13.1429 | -0.8106 | 28 |
| trend | 1.7857 | 0.9622 | 28 |
