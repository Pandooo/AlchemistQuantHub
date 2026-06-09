# cn_fund_portfolio — 基金调仓行业映射 matrix 衍生管线

## 概述

从 `.data/raw/gild/cn_fund_portfolio/` 公募基金季报前十大重仓股明细，结合 `.data/raw/gild/cn_fund_basicinfo/` 基金基本信息和中信一级行业状态 matrix，生成 TEAM 行业轮动策略三需要的行业级基金调仓方向统计。

当前入口生成五类 matrix:

- `.data/matrix/gild_cn_fund_portfolio_ootv_long.parquet`
- `.data/matrix/gild_cn_eq_industry_fund_portfolio_quarterly_buy_ratio.parquet`
- `.data/matrix/gild_cn_eq_industry_fund_portfolio_quarterly_n_count.parquet`
- `.data/matrix/gild_cn_fund_portfolio_quarterly_t_leading_score.parquet`
- `.data/matrix/gild_cn_eq_industry_fund_portfolio_quarterly_t_leading_score.parquet`

## 转换口径

1. 基金样本按用户确认的“公募主动权益基金”定义为三类: 股票型、灵活配置型、偏股混合型。
2. Gild 字段映射:
   - 股票型: `fundtypecode = 1101`
   - 灵活配置型: `fundtypecode = 1103` 且 `invest_style_name` 含“灵活配置型”
   - 偏股混合型: `fundtypecode = 1103` 且 `invest_style_name` 含“积极配置”或“行业混合”
   - 同时要求 `investmenttype = 16`, `fundnature = 1`, `iffof != 1`, `ifpensiontarget != 1`
3. 重复基金处理: 候选份额按 `maincode` 归一为一只基金; 同一 `maincode/reportdate/infopubldate` 有多份额披露时, 优先保留主代码份额, 否则保留披露股票数最多的份额; 后续一只基金只记一票。
4. 不默认剔除发起式基金 (`ifinitiatingfund=2`), 因原文未给该约束; 只在诊断中做敏感性检查。
5. `MF_KeyStockPortfolio` 明细只保留 `serialnumber <= 10`，并保留 `investtype in (1,2)` 的综合/积极投资披露行。
6. 持仓权重使用 `ratioinnv`，边际变化为同一基金同一股票本期权重减上一期权重。
7. 新进重仓股按上一期权重 0 处理，退出重仓股按本期权重 0 处理。
8. 仅保留 `abs(delta_ratioinnv) >= 0.05` 的显著调仓记录。
9. 股票行业用 `gild_cn_eq_stock_industry_zx1_firstindustrycode` 按披露日 PIT 映射，再转换到中信一级行业指数代码。

## 使用

```bash
.venv/bin/python3 data/pipeline/sources/gild/cn_fund_portfolio/build_portfolio_long_matrix.py --dry-run
.venv/bin/python3 data/pipeline/sources/gild/cn_fund_portfolio/build_portfolio_long_matrix.py
.venv/bin/python3 data/pipeline/sources/gild/cn_fund_portfolio/build_industry_flow_matrix.py --dry-run
.venv/bin/python3 data/pipeline/sources/gild/cn_fund_portfolio/build_industry_flow_matrix.py
.venv/bin/python3 data/pipeline/sources/gild/cn_fund_portfolio/build_team_fund_factor_matrix.py --dry-run
.venv/bin/python3 data/pipeline/sources/gild/cn_fund_portfolio/build_team_fund_factor_matrix.py
```

## 已知限制

- 基金基本信息是 snapshot，不能还原历史基金类型迁移；active equity 三类口径是当前档案近似。
- 季报只披露前十大重仓股，退出前十大按权重归零处理，无法观察退出后真实持仓。
- T 因子使用当前基金基本信息 snapshot 近似主动权益基金历史样本，无法还原基金类型历史迁移。
- 发起式基金不默认剔除, 因原文只写“公募主动权益基金”。
