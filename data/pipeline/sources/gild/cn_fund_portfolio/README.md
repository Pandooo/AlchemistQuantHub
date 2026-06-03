# cn_fund_portfolio — 基金调仓行业映射 matrix 衍生管线

## 概述

从 `.data/raw/gild/cn_fund_portfolio/` 公募基金季报前十大重仓股明细，结合 `.data/raw/gild/cn_fund_basicinfo/` 基金基本信息和中信一级行业状态 matrix，生成 TEAM 行业轮动策略三需要的行业级基金调仓方向统计。

当前入口生成四个 matrix:

- `.data/matrix/gild_cn_eq_industry_fund_portfolio_quarterly_buy_ratio.parquet`
- `.data/matrix/gild_cn_eq_industry_fund_portfolio_quarterly_n_count.parquet`
- `.data/matrix/gild_cn_fund_portfolio_quarterly_t_leading_score.parquet`
- `.data/matrix/gild_cn_eq_industry_fund_portfolio_quarterly_t_leading_score.parquet`

## 转换口径

1. 基金样本按报告“公募主动权益基金”近似为 `fundtypecode in (1101, 1103)` 且 `investmenttype = 16`。
2. 持仓权重使用 `ratioinnv`，边际变化为同一基金同一股票本期权重减上一期权重。
3. 新进重仓股按上一期权重 0 处理，退出重仓股按本期权重 0 处理。
4. 仅保留 `abs(delta_ratioinnv) >= 0.05` 的显著调仓记录。
5. 股票行业用 `gild_cn_eq_stock_industry_zx1_firstindustrycode` 按披露日 PIT 映射，再转换到中信一级行业指数代码。

## 使用

```bash
.venv/bin/python3 data/pipeline/sources/gild/cn_fund_portfolio/build_industry_flow_matrix.py --dry-run
.venv/bin/python3 data/pipeline/sources/gild/cn_fund_portfolio/build_industry_flow_matrix.py
.venv/bin/python3 data/pipeline/sources/gild/cn_fund_portfolio/build_team_fund_factor_matrix.py --dry-run
.venv/bin/python3 data/pipeline/sources/gild/cn_fund_portfolio/build_team_fund_factor_matrix.py
```

## 已知限制

- 基金基本信息是 snapshot，不能还原历史基金类型迁移；active equity 口径是当前档案近似。
- 季报只披露前十大重仓股，退出前十大按权重归零处理，无法观察退出后真实持仓。
- T 因子使用当前基金基本信息 snapshot 近似主动权益基金历史样本，无法还原基金类型历史迁移。
