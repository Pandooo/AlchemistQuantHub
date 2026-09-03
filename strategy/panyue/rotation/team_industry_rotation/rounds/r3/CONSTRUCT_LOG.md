# r3 construct log

- round: r3
- phase: construct
- date: 2026-06-03
- scope: data repair only; `exploration/strategy.py` unchanged.

## Changes

- Rebuilt Gild fund portfolio derived matrices after adding explicit `serialnumber <= 10` and `investtype in (1,2)` filters in the shared `cn_fund_portfolio` pipeline loader.
- Rebuilt:
  - `gild_cn_eq_industry_fund_portfolio_quarterly_buy_ratio`
  - `gild_cn_eq_industry_fund_portfolio_quarterly_n_count`
  - `gild_cn_fund_portfolio_quarterly_t_leading_score`
  - `gild_cn_eq_industry_fund_portfolio_quarterly_t_leading_score`

## Diagnostic Carry-Over

- r2 fund audit found the p36 fund anchor remains directionally reversed under current formula.
- Threshold variants, previous-fund-score mapping, and Q2/Q4 full-holding local diagnostics did not remove the reversal.
- No sign inversion was applied in construct because the original report explicitly defines `SHT = holding fund count share - negotiable market value share`, `delta_w=+1/-1`, and `industry_factor = mean(delta_w * FundScore)`.

## Status

- construct_status: PASS_WITH_ALIGN_BLOCKER
- next: run r3 backtest and diagnostics, then update align report.
