# ALIGN REPORT - r7 fund pool repair

- round: r7
- date: 2026-06-03
- mode: full
- status: aligned_not_standard_ready
- standard_ready: false

## 1. Scope

r7 implements the user-confirmed active equity fund pool for strategy 3:

- stock funds: `fundtypecode=1101`
- flexible allocation funds: `fundtypecode=1103` and `invest_style_name` contains `灵活配置型`
- partial-stock hybrid funds: `fundtypecode=1103` and `invest_style_name` contains `积极配置` or `行业混合`
- keep `investmenttype=16`, `fundnature=1`, `iffof!=1`, `ifpensiontarget!=1`
- collapse duplicate share classes by `maincode`
- keep initiating funds because the source report does not disclose an initiating-fund exclusion

Gild `invest_style_name` has no direct `偏股` label in the current raw dictionary. The partial-stock hybrid mapping therefore uses active/aggressive allocation and industry hybrid labels.

## 2. Data Repair Result

| item | result |
|---|---:|
| active candidate share classes | 10,146 |
| active funds after `maincode` collapse | 5,704 |
| holding funds used by portfolio matrices | 5,401 |
| fund T score funds | 5,272 |
| industry T score rows | 2,488 |
| industry count | 30 |
| matrix date range | 2003-01-21 to 2026-04-22 |

Rebuilt matrices:

- `gild_cn_eq_industry_fund_portfolio_quarterly_buy_ratio`
- `gild_cn_eq_industry_fund_portfolio_quarterly_n_count`
- `gild_cn_fund_portfolio_quarterly_t_leading_score`
- `gild_cn_eq_industry_fund_portfolio_quarterly_t_leading_score`

Matrix validation: PASS. All four matrices use `(ann_date, biz_date)` MultiIndex.

## 3. Backtest Result

All three strategies ran successfully with no SUSPECT.

| strategy_code | annualized_return | sharpe | max_drawdown | trades |
|---|---:|---:|---:|---:|
| `TEAM_TREND_CROWD_FUNDAMENTAL_V1` | 15.43% | 0.6818 | -49.53% | 926 |
| `TEAM_HIGH_PROSPERITY_TREND_CROWD_V1` | 14.10% | 0.5991 | -52.41% | 1481 |
| `TEAM_FUND_LEADING_INDUSTRY_V1` | 5.18% | 0.2593 | -39.65% | 406 |

Excess diagnostics:

| strategy_code | annualized_excess | excess_maxdd | IR |
|---|---:|---:|---:|
| `TEAM_TREND_CROWD_FUNDAMENTAL_V1` | 7.05% | -16.64% | 0.6476 |
| `TEAM_HIGH_PROSPERITY_TREND_CROWD_V1` | 5.82% | -25.20% | 0.7090 |
| `TEAM_FUND_LEADING_INDUSTRY_V1` | -3.57% | -42.48% | -0.3515 |

## 4. Anchor Review

| anchor | source value | r7 value | verdict | audit |
|---|---:|---:|---|---|
| A1 trend long-short annualized excess | 9.43% | 9.27% | within | trend signal aligns well |
| A2 crowd long-short annualized excess | 4.11% | 1.75% | below | stock-level crowd repair improves consistency but alpha remains weak |
| A3 trend+crowd long-short annualized excess | 11.82% | 9.43% | below | two-dimensional signal direction is right, magnitude lower |
| A4 strategy 1 annualized return | 17.03% | 15.43% | below/slight | acceptable magnitude |
| A5 strategy 1 annualized excess | 8.75% | 7.05% | below/slight | acceptable magnitude |
| A6 strategy 1 excess max drawdown | -20.72% | -16.64% | within/better | no issue |
| A7 strategy 2 annualized return | 18.05% | 14.10% | below | analyst/financial composite still lower than report |
| A8 strategy 2 annualized excess | 9.77% | 5.82% | below | main strategy not yet fully aligned |
| A9 strategy 2 information ratio | 1.19 | 0.7090 | below | same as A8 |
| A10 fund top3 long excess | 9.81% | -4.38% | flag | fund signal direction/effect remains wrong |
| A11 fund top3-bottom3 annualized return | 13.75% | -7.07% | flag | fund signal long-short is opposite |
| A12 fund 2023-since long-short annualized return | 16.34% | -6.42% | flag | recent sample also opposite |
| A13 p36 latest rank summary | 0-28 ranks | fund Spearman -0.8079 | flag | fund latest cross-section is near inverse of report |
| A14 factor IC summary | user anchor | fund IC -0.0026, t=-0.16 | flag | fund factor has no positive next-month rank IC |

## 5. Factor IC and Crowd Checks

Core factor IC:

| factor | alpha_rank_ic | IC t | hit_rate |
|---|---:|---:|---:|
| trend | 0.0429 | 1.64 | 59.06% |
| crowd_alpha | 0.0184 | 0.85 | 53.80% |
| two_dim | 0.0511 | 2.33 | 60.82% |
| financial | 0.0271 | 1.55 | 50.88% |
| composite | 0.0471 | 2.64 | 55.56% |
| fund | -0.0026 | -0.16 | 52.05% |

Crowd component notes:

- `crowd_stock_vol_beta` is the current strategy panel: long-short 1.75%, IC 0.0184.
- `crowd_stock_vol_barra_beta` diagnostic is stronger: long-short 8.66%, IC 0.0430.
- This remains a diagnostic candidate only. r7 does not change crowd beta source or any sign convention.

## 6. Automated Align Checks

| check | result |
|---|---|
| `spec_diff.py --round r7` | custom anchors A1-A14 are unmatched by automatic parser; diagnostics used for manual anchor review |
| `check_spec_params.py` | PASS, 50 parameters extracted; includes `active_equity_fund_pool` |
| `check_impl_details.py` | partial/possible coverage only; no blocking hard failure |
| `check_fitting_behavior.py` | PASS, 0 findings |
| `check_backtest_engine_compliance.py` | PASS, 0 static violations |
| `check_family_consistency.py` | PASS |

## 7. Conclusion

r7 fixes the fund pool definition and duplicate-fund handling, but it does not solve strategy 3. The remaining blocker is not broad FOF/pension/duplicate contamination. Evidence points to the fund T factor construction or upstream vendor field semantics:

- latest p36 fund rank is almost inverse to the report (`Spearman=-0.8079`);
- fund top3 long-only excess is negative;
- fund top3-bottom3 long-short return is negative in the full sample and 2023-since sample;
- fund next-month IC is approximately zero.

Do not standardize this research yet.

## 8. Recommended Next Step

Run a focused r8 fund-factor audit before any sign or formula change:

1. Decompose p21 `stock_hot`, `delta_stock_hot`, `W(t-1)`, raw IFL and MA3 at the latest p36 date.
2. Compare industry ranks before and after each sub-step to locate the inversion.
3. Validate whether report's `SH_T` uses fund-count share, holding-share share, holding-market-value share, or another stock hotness definition.
4. Only after that checkpoint decide whether the issue is `[DATA_CONSUME]`, `[FACTOR_SPEC]`, or vendor `[DATA]`.
