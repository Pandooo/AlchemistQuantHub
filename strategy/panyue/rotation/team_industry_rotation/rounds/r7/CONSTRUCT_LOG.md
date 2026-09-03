# r7 construct log

- round: r7
- phase: construct
- date: 2026-06-03
- scope: fund pool data repair for strategy 3.

## Changes

- Rebuilt Gild fund portfolio matrices using the user-confirmed active equity fund pool:
  - stock funds: `fundtypecode=1101`
  - flexible allocation funds: `fundtypecode=1103` and `invest_style_name` contains `灵活配置型`
  - partial-stock hybrid funds: `fundtypecode=1103` and `invest_style_name` contains `积极配置` or `行业混合`
- Kept `investmenttype=16`, `fundnature=1`, `iffof!=1`, `ifpensiontarget!=1`.
- Collapsed duplicate share classes by `maincode`; one representative disclosure is kept per `maincode/reportdate/infopubldate`, then downstream fund votes use `maincode`.
- Kept initiating funds in the default pool because the source report only states `公募主动权益基金` and does not disclose an initiating-fund exclusion.
- Rebuilt:
  - `gild_cn_eq_industry_fund_portfolio_quarterly_buy_ratio`
  - `gild_cn_eq_industry_fund_portfolio_quarterly_n_count`
  - `gild_cn_fund_portfolio_quarterly_t_leading_score`
  - `gild_cn_eq_industry_fund_portfolio_quarterly_t_leading_score`

## Checks

- `py_compile` for the two Gild fund matrix builders: PASS.
- dry-run matrix summary:
  - active candidate fund share classes: 10,146
  - active funds after `maincode` collapse: 5,704
  - holding funds used by portfolio matrices: 5,401
  - fund T score funds: 5,272
  - industry T score rows: 2,488
- matrix shape check: PASS, all four matrices use `(ann_date, biz_date)` MultiIndex.
