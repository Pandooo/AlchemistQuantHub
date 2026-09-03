# Legacy SINGLE_FACTORS_DAILY 数据盘点与已裁决方案

生成日期：2026-06-04

## 本轮调整

本版按用户要求重分类：不再把 Gild 财务 matrix 作为 `M0/M0A` 依据；凡原 `M0/M0A` 因子能在 RiceQuant raw fin 或 RiceQuant factor 中找到替代字段，统一改入 `M1`，表示需要先走 raw/factor→matrix，再施工因子。

保留 `M0` 的只有纯非财务行情项 `LONG_MOMENTUM`；`M0A` 本轮清空。股东户数不是 fin/factor，但有 RQ raw，因此也改入 `M1`。

2026-06-03 追加：用户已明确 `M` 项和 `D` 项全部选择 A 方案；`S1` 三个语义冲突项直接采用 S 审计方案：因子名/描述与旧实现冲突时以旧代码事实源为准，锚点审计比较旧版输出，不按中文名或现代语义纠偏。

2026-06-04 追加：Wind D2 中 `AOG` 所需 000905.SH 指数开盘/昨收与三类公告事件、`UMR_*` 所需 881001.WI 全 A 指数收盘均已从本地 Wind raw 转成 matrix，并完成 factor.py 消费层接入。Wind `cn_eq_stock_valinfo` 的 `s_val_mv` 与 `net_incr_cash_cash_equ_ttm` 已转成 matrix，`CFP_LOG_OLS_RESID` 按旧代码口径转为可计算。`ADVOOPER`、`CASH_EQUI`、`SUR` 也已按本地 raw/matrix 和旧代码事实源转为可计算。Wind `cn_eq_stock_consensus_rolling` 已从本地下载包导入 raw，并构建 `net_profit` / `est_oper_revenue` 的 `YOY` / `YOY2` matrix，4 个 Wind rolling forecast 因子已转可计算。当前严格可计算状态更新为 `replicable=174`、`needs_data=91`、`needs_anchor_check=0`。严格申万 801 行业收益/成分仍为 raw 级真缺口，不用 Wind 882 行业或 GoGoal 替代。

2026-06-05 追加：用户裁决指数 `open/preclose` 保留现有 Wind `cn_eq_index_mktinfo_1d` 口径；`UMR_*` 不再依赖 881001 专用 matrix 名，改为使用 Wind 全指数收盘价 `wind_cn_eq_index_1d_s_dq_close`，消费层按 `881001.WI` 切列。PB 估值输入按用户要求从 Gild `pb` 切换为 RiceQuant `pb_ratio_lyr`，相关估值自算因子仍按放宽阈值验收。

2026-06-05 追加：temp matrix 已按数据语义命名规范迁移为 `temp_<src>_<region>_<asset>_<category>_<freq>_<indicator>`。当前四个 owner temp matrix 为 `temp_gogoal_cn_eq_stock_forecast_1d_np_adjust_rate`、`temp_gogoal_cn_eq_stock_forecast_1d_net_profit_surprise`、`temp_gild_cn_fund_portfolio_q_top10_holding_mktcap_chg`、`temp_ricequant_cn_eq_stock_industry_1d_sw1_static_firstindustrycode`；旧的研究项目名式 temp matrix 已删除。

## RQ 替代数据盘点

| 数据族 | RQ 候选 | 覆盖用途 |
|---|---|---|
| 财务三表 PIT | `cn_cs_fin/is/ALL`, `cn_cs_fin/bs/ALL`, `cn_cs_fin/cf/ALL` | OP/NP/NPM/现金流/资产负债/ROE/EPS/增长稳定性等原 M0/M0A 财务类 |
| RQ 财务因子 | `cn_cs_factor_financial_1d` | `net_profit_parent_company_mrq_0`, `net_profit_parent_company_ttm_0`, `operating_revenue_mrq_0`, `cash_flow_from_operating_activities_mrq_0`, `cash_equivalent_mrq_0`, `return_on_invested_capital`, `return_on_invested_capital_ttm` 等 |
| RQ 盈利因子 | `cn_cs_factor_profitability_1d` | `gross_profit_margin_ttm`, `net_profit_margin_ttm`, `return_on_asset_net_profit_ttm`, `net_profit_growth_ratio_ttm` 等 |
| RQ 估值因子 | `cn_cs_factor_valuation_1d` | `market_cap`, `pb_ratio_lyr`, `pe_ratio_ttm`, `ps_ratio_ttm` 等 |
| RQ 股东户数 | `cn_cs_holder_number` | `HOLDER_NUMBER_INCREASE*`；非 fin/factor，但可由 RQ raw 建 matrix |
| RQ 涨跌停价 | `cn_cs_quote_1d.limit_up` / `limit_down` | RQ 可从未复权 `close` 与涨跌停价派生完整日频涨跌停状态；2026 年与 Wind `UP_DOWN_LIMIT_STATUS` 交集 503,762 行完全一致。旧脚本 `REVERSE_*_NONLIMIT` / `LONG_MOMENTUM` 实际 SQL 过滤 `UP_DOWN_LIMIT_STATUS=1`，复现时仍只剔除旧代码指定的涨停侧。 |
| RQ ROIC factor 列表 | `return_on_invested_capital`, `return_on_invested_capital_ttm` | 已按目标指标并入 `cn_cs_factor_financial_1d`，完成 2005-2026 历史 backfill 与 matrix 构建；不走 chunk 口径 |

## 结论先行

本轮盘点对象为 `factor/research/panyue/legacy_single_factors_daily/exploration/factor.py` 中旧因子的裁决与施工状态。按当前施工后，当前注册数为 265 个，其中 `replicable=174`、`needs_data=91`、`needs_anchor_check=0`。

| 动作 | 数量 | 已裁决方案 |
|---|---:|---|
| M0 本地非财务 matrix 可直接实现 | 0 | 已完成 `LONG_MOMENTUM` |
| M0A 本地 matrix 可实现但需公式锚点审计 | 0 | 本轮清空，不作为审批口径 |
| M1 RQ raw/factor 或其他 raw 候选已有，需 raw→matrix | 86 | 已裁决 A：继续 raw/factor→matrix 数据施工 |
| D1 需要补拉/补全数据源 raw | 0 | 已裁决 A：ROIC 与 QFII Gild raw→matrix→factor 均已完成 |
| D2 Wind/指数/行业口径已裁决 | 15 | 全部选择 A：`AOG`、`UMR_*`、4 个 Wind rolling forecast 已完成；严格申万行业仍待 raw 补齐 |
| S1 旧代码语义冲突 | 3 | 已裁决 S：以旧代码事实源为准，已转可计算；后续仍做旧输出锚点审计 |

## M 项施工进度

已完成并通过 smoke/静态检查的 M 项输出共 66 个：

- `M0`: `LONG_MOMENTUM`
- `M1`: `ADVOOPER`
- `M1`: `OP_Q`, `OP_Q_YOY`, `OP_Q_DELTA`, `OP_Q_QOQ`, `OP_Q_DELTA_Q`, `OP_Q_YOY_DELTA_Q`, `OP_Q_YOY_QOQ`
- `M1`: `NET_CASH_Q`, `NET_CASH_Q_YOY`, `NET_CASH_Q_DELTA`, `NET_CASH_Q_QOQ`, `NET_CASH_Q_DELTA_Q`, `NET_CASH_Q_YOY_DELTA_Q`, `NET_CASH_Q_YOY_QOQ`
- `M1`: `OP_YTD`, `OP_YTD_YOY`, `OP_YTD_DELTA`, `OP_YTD_QOQ`, `OP_YTD_DELTA_Q`, `OP_YTD_YOY_DELTA_Q`, `OP_YTD_YOY_QOQ`
- `M1`: `NP_Q`, `NP_Q_YOY`, `NP_Q_DELTA`, `NP_Q_QOQ`, `NP_Q_DELTA_Q`, `NP_Q_YOY_DELTA_Q`, `NP_Q_YOY_QOQ`
- `M1`: `NP_YTD`, `NP_YTD_YOY`, `NP_YTD_DELTA`, `NP_YTD_QOQ`, `NP_YTD_DELTA_Q`, `NP_YTD_YOY_DELTA_Q`, `NP_YTD_YOY_QOQ`
- `M1`: `NP_TTM`, `NP_TTM_YOY`, `NP_TTM_DELTA`, `NP_TTM_QOQ`, `NP_TTM_DELTA_Q`, `NP_TTM_YOY_DELTA_Q`, `NP_TTM_YOY_QOQ`
- `M1`: `NET_CASH_YTD`, `NET_CASH_YTD_YOY`, `NET_CASH_YTD_DELTA`, `NET_CASH_YTD_QOQ`, `NET_CASH_YTD_DELTA_Q`, `NET_CASH_YTD_YOY_DELTA_Q`, `NET_CASH_YTD_YOY_QOQ`
- `M1`: `NET_CASH_TTM`, `NET_CASH_TTM_YOY`, `NET_CASH_TTM_DELTA`, `NET_CASH_TTM_QOQ`, `NET_CASH_TTM_DELTA_Q`, `NET_CASH_TTM_YOY_DELTA_Q`, `NET_CASH_TTM_YOY_QOQ`
- `M1`: `HOLDER_NUMBER_INCREASE_QS`, `HOLDER_NUMBER_INCREASE`
- `M1`: `REVERSE_1M_NONLIMIT`, `REVERSE_2M_NONLIMIT`, `REVERSE_3M_NONLIMIT`, `REVERSE_6M_NONLIMIT`, `REVERSE_12M_NONLIMIT`, `REVERSE_2M_NONOPENLIMIT`

同时将 `HOLDER_NUMBER_YOY` / `HOLDER_NUMBER_QOQ` 的依赖从日频 `sparse_ffill` 改为 `preserve_pit_history=True`，按 `ann_date + biz_date` 的报告期序列计算，避免公告日扁平化后季度序列错位。

## D 项施工进度

已完成并通过 smoke/静态检查的 D 项输出共 25 个：

- `D1`: `ROIC_Q`, `ROIC_Q_YOY`, `ROIC_Q_DELTA`, `ROIC_Q_QOQ`, `ROIC_Q_DELTA_Q`, `ROIC_Q_YOY_DELTA_Q`, `ROIC_Q_YOY_QOQ`
- `D1`: `ROIC_TTM`, `ROIC_TTM_YOY`, `ROIC_TTM_DELTA`, `ROIC_TTM_QOQ`, `ROIC_TTM_DELTA_Q`, `ROIC_TTM_YOY_DELTA_Q`, `ROIC_TTM_YOY_QOQ`
- `D1`: `QFII_MKTCAP`
- `D2`: `AOG`
- `D2`: `UMR_1M`, `UMR_2M`, `UMR_3M`, `UMR_6M`, `UMR_12M`
- `D2`: `FORECAST_OP_YOY_FY1_WIND`, `FORECAST_OP_YOY_FY2_WIND`, `FORECAST_NP_YOY_FY1_WIND`, `FORECAST_NP_YOY_FY2_WIND`

ROIC 数据按用户裁决并入 `cn_cs_factor_financial_1d`，使用目标字段 `return_on_invested_capital` 与 `return_on_invested_capital_ttm`，未使用 chunk 口径。

Wind D2 中已完成的 matrix/消费层对应关系：

- `AOG`: Wind `000905.SH` 指数开盘/昨收 matrix + Wind 财报、业绩快报、业绩预告公告事件 matrix；消费层将非交易日公告映射到不早于公告日的最近交易日后取开盘跳空超额。
- `UMR_*`: Wind 全指数收盘 matrix `wind_cn_eq_index_1d_s_dq_close`；消费层切出 `881001.WI`，按旧版 10 日真实波动风险权重与 881001.WI 日收益做超额收益加权。
- `FORECAST_*_WIND`: Wind `AShareConsensusRollingData` 全表 raw 已导入；matrix 层拆出 `net_profit` / `est_oper_revenue` 的 `YOY` / `YOY2` 稀疏观察值。消费层按旧脚本事实源处理，尤其 FY1 Wind SQL 使用 `YOY` 选日期但取 `YOY2` 值的旧口径。

Wind rolling forecast 短区间 smoke（2024-12-23 至 2024-12-27，全 A，六口径输出）：

- `FORECAST_OP_YOY_FY1_WIND`: `score_n_raw` 非空 18,634，日非空 3,726~3,728。
- `FORECAST_OP_YOY_FY2_WIND`: `score_n_raw` 非空 18,714，日非空 3,742~3,744。
- `FORECAST_NP_YOY_FY1_WIND`: `score_n_raw` 非空 18,556，日非空 3,710~3,713。
- `FORECAST_NP_YOY_FY2_WIND`: `score_n_raw` 非空 18,724，日非空 3,744~3,746。

## 已裁决口径

1. `M1`：全部选择 A。先把 RQ raw fin / RQ factor 候选字段转成标准 matrix；施工后每个因子再按旧公式做锚点审计。
2. `D1`：ROIC 已按目标指标并入 RQ `cn_cs_factor_financial_1d` 并完成 2005-2026 raw backfill + matrix 构建；QFII 已走 Gild `StockHoldingSt` QFII 统计字段完成 raw→matrix→factor 接入。
3. `D2`：全部选择 A 方案。AOG/UMR/Wind rolling consensus 已严格补 Wind 旧源或旧口径所需数据；严格申万 801 行业收益/成分仍待 raw，Wind 一致预期坚持本地 Wind，不使用 GoGoal 或中证全指替代。
4. `S1`：采用 S 审计方案。`CASH_EQUI`、`SUR`、`CFP_LOG_OLS_RESID` 的旧代码实际实现与中文名/描述冲突时，以旧脚本代码事实源为准；当前三项已转为可计算，align 不按中文名纠偏，只比较旧版输出锚点。

## 裁决记录

```text
M1：已裁决 A。先做 RQ raw fin / RQ factor / RQ quote limit → matrix，禁止直接读 raw；矩阵完成后逐因子做旧公式锚点审计。
D1：已裁决 A。ROIC 使用 RQ `cn_cs_factor_financial_1d` 目标指标字段补拉历史并已完成；QFII 使用 Gild StockHoldingSt QFII 统计字段完成 raw→matrix→factor 接入；不得用预测 ROIC、公募基金持仓或 chunk 临时口径冒充。
D2：已裁决 A。严格旧源/旧口径补数据施工；Wind 指数/行业/一致预期不得用本地 B 方案替代。
S1：已裁决 S。修改审计方案，旧代码事实源优先；CASH_EQUI/SUR/CFP_LOG_OLS_RESID 已按旧实现转为 replicable，后续旧输出锚点确认只影响对齐结论，不再作为 raw 级不可计算阻塞。
```

## 逐因子盘点

### M0 本地非财务 matrix 可直接实现（原 1，已完成）

| 因子 | 旧方法族 | 口径 | 可用数据/缺口 | 已裁决方案 |
|---|---|---|---|---|
| LONG_MOMENTUM | LONG_MOMENTUM | 非财务行情因子，保留本地 matrix 直接实现 | 不依赖 Gild 财务 matrix；旧逻辑只依赖个股行情、涨跌停过滤和市场均值。本地 RiceQuant 行情 `close/limit_up/limit_down` 可派生完整 `UP_DOWN_LIMIT_STATUS`，不再使用一字板 `limit_hit` 降维替代。 | 已裁决 A：批准实现并做锚点审计 |

### M0A 本地 matrix 可实现但需公式锚点审计（0）

本轮无。

### M1 RQ raw/factor 或其他 raw 候选已有，需 raw→matrix（原 151；65 已完成，86 待施工；S1 独立按审计方案处理）

| 因子 | 旧方法族 | 口径 | 可用数据/缺口 | 已裁决方案 |
|---|---|---|---|---|
| ADVOOPER | ADVOOPER | 已完成：RQ raw fin 预收/合同负债与营收 matrix | 使用 `advance_from_customers + contract_liabilities` 除以 `operating_revenueTTM`，按旧 `i_ADVOOPER_PCT` 事实源施工；短区间 smoke 已通过。 | 已裁决 A：按 RQ raw fin matrix 严格实现旧口径 |
| REVERSE_12M_NONLIMIT | REVERSE_12M_NONLIMIT | RQ raw 涨跌停价可用，已建 matrix | RQ `cn_cs_quote_1d.limit_up/limit_down` 已落 2000-01-04 至 2026-06-02，字段非空。可从未复权 close 派生完整日频 `UP_DOWN_LIMIT_STATUS`；旧版 `NONLIMIT` SQL 指定 `UP_DOWN_LIMIT_STATUS=1`，复现时只剔除旧代码指定的涨停侧。 | 已裁决 A：用 RQ quote 派生状态严格实现 |
| REVERSE_1M_NONLIMIT | REVERSE_1M_NONLIMIT | RQ raw 涨跌停价可用，已建 matrix | RQ `cn_cs_quote_1d.limit_up/limit_down` 已落 2000-01-04 至 2026-06-02，字段非空。可从未复权 close 派生完整日频 `UP_DOWN_LIMIT_STATUS`；旧版 `NONLIMIT` SQL 指定 `UP_DOWN_LIMIT_STATUS=1`，复现时只剔除旧代码指定的涨停侧。 | 已裁决 A：用 RQ quote 派生状态严格实现 |
| REVERSE_2M_NONLIMIT | REVERSE_2M_NONLIMIT | RQ raw 涨跌停价可用，已建 matrix | RQ `cn_cs_quote_1d.limit_up/limit_down` 已落 2000-01-04 至 2026-06-02，字段非空。可从未复权 close 派生完整日频 `UP_DOWN_LIMIT_STATUS`；旧版 `NONLIMIT` SQL 指定 `UP_DOWN_LIMIT_STATUS=1`，复现时只剔除旧代码指定的涨停侧。 | 已裁决 A：用 RQ quote 派生状态严格实现 |
| REVERSE_2M_NONOPENLIMIT | REVERSE_2M_NONOPENLIMIT | RQ raw 开盘/昨收/涨跌停价可用，需建 matrix | RQ `cn_cs_quote_1d.open/prev_close/limit_up/limit_down` 已落 2000-01-04 至 2026-06-02；Gild price_limit 可作涨跌停价校验。注意旧版该因子不是用 status，而是 `open / last_close - 1 < 0.099` 的近似过滤，需要按旧代码保留该口径。 | 已裁决 A：用 RQ quote 建 matrix 后严格实现旧近似口径 |
| REVERSE_3M_NONLIMIT | REVERSE_3M_NONLIMIT | RQ raw 涨跌停价可用，已建 matrix | RQ `cn_cs_quote_1d.limit_up/limit_down` 已落 2000-01-04 至 2026-06-02，字段非空。可从未复权 close 派生完整日频 `UP_DOWN_LIMIT_STATUS`；旧版 `NONLIMIT` SQL 指定 `UP_DOWN_LIMIT_STATUS=1`，复现时只剔除旧代码指定的涨停侧。 | 已裁决 A：用 RQ quote 派生状态严格实现 |
| REVERSE_6M_NONLIMIT | REVERSE_6M_NONLIMIT | RQ raw 涨跌停价可用，已建 matrix | RQ `cn_cs_quote_1d.limit_up/limit_down` 已落 2000-01-04 至 2026-06-02，字段非空。可从未复权 close 派生完整日频 `UP_DOWN_LIMIT_STATUS`；旧版 `NONLIMIT` SQL 指定 `UP_DOWN_LIMIT_STATUS=1`，复现时只剔除旧代码指定的涨停侧。 | 已裁决 A：用 RQ quote 派生状态严格实现 |
| BP_LOG_OLS_RESID | BP_LOG_OLS_RESID | RQ raw fin / valuation factor 有净资产/市值替代，需建 matrix | RQ raw fin: bs/ALL equity_parent_company、total_equity；RQ factor valuation: market_cap、pb_ratio_lyr/pb_ratio_ttm。原 M0 改入 M1。 | 已裁决 A：raw/factor→matrix 后复刻 OLS |
| CASH_OF_NP_TTM | CASH_OF_NP_TTM | RQ raw fin 有现金流/净利替代，需建 matrix | RQ raw fin: cf/ALL cash_flow_from_operating_activities；is/ALL adjusted_net_profit / net_profitTTM。原 M0 改入 M1。 | 已裁决 A：raw/factor→matrix 后严格实现 |
| EPS_ACCELERATION | EPS_ACCELERATION | RQ raw fin / factor 有 EPS 候选，需建 matrix | RQ raw fin: is/ALL basic_earnings_per_share；RQ FIELD_INDEX: basic_eps、eps_cut_epscut、eps_cut_weighted、basic_eps_yoy。原 M0A 改入 M1。 | 已裁决 A：raw/factor→matrix 后按旧 EPS 公式实现 |
| EPS_ACCELERATION2 | EPS_ACCELERATION2 | RQ raw fin / factor 有 EPS 候选，需建 matrix | RQ raw fin: is/ALL basic_earnings_per_share；RQ FIELD_INDEX: basic_eps、eps_cut_epscut、eps_cut_weighted、basic_eps_yoy。原 M0A 改入 M1。 | 已裁决 A：raw/factor→matrix 后按旧 EPS 公式实现 |
| EPS_ACCELERATION3 | EPS_ACCELERATION3 | RQ raw fin / factor 有 EPS 候选，需建 matrix | RQ raw fin: is/ALL basic_earnings_per_share；RQ FIELD_INDEX: basic_eps、eps_cut_epscut、eps_cut_weighted、basic_eps_yoy。原 M0A 改入 M1。 | 已裁决 A：raw/factor→matrix 后按旧 EPS 公式实现 |
| EPS_TTM_ACCELERATION | EPS_TTM_ACCELERATION | RQ raw fin / factor 有 EPS 候选，需建 matrix | RQ raw fin: is/ALL basic_earnings_per_share；RQ FIELD_INDEX: basic_eps、eps_cut_epscut、eps_cut_weighted、basic_eps_yoy。原 M0A 改入 M1。 | 已裁决 A：raw/factor→matrix 后按旧 EPS 公式实现 |
| EPS_TTM_ACCELERATION2 | EPS_TTM_ACCELERATION2 | RQ raw fin / factor 有 EPS 候选，需建 matrix | RQ raw fin: is/ALL basic_earnings_per_share；RQ FIELD_INDEX: basic_eps、eps_cut_epscut、eps_cut_weighted、basic_eps_yoy。原 M0A 改入 M1。 | 已裁决 A：raw/factor→matrix 后按旧 EPS 公式实现 |
| EPS_TTM_ACCELERATION3 | EPS_TTM_ACCELERATION3 | RQ raw fin / factor 有 EPS 候选，需建 matrix | RQ raw fin: is/ALL basic_earnings_per_share；RQ FIELD_INDEX: basic_eps、eps_cut_epscut、eps_cut_weighted、basic_eps_yoy。原 M0A 改入 M1。 | 已裁决 A：raw/factor→matrix 后按旧 EPS 公式实现 |
| EP_LOG_OLS_RESID | EP_LOG_OLS_RESID | RQ raw fin / valuation factor 有盈利/市值替代，需建 matrix | RQ raw fin: adjusted_net_profit、net_profitTTM；RQ factor valuation: market_cap。原 M0 改入 M1。 | 已裁决 A：raw/factor→matrix 后复刻 OLS |
| EP_OLS_TTM | EP_OLS_TTM | RQ raw fin / valuation factor 有盈利/市值替代，需建 matrix | RQ raw fin: adjusted_net_profit、net_profitTTM；RQ factor valuation: market_cap。原 M0 改入 M1。 | 已裁决 A：raw/factor→matrix 后复刻 OLS |
| FIX_CONST_IN_PROG | FIX_CONST_IN_PROG | RQ raw fin 有资产负债字段候选，需补字段并建 matrix | RQ raw fin bs/ALL 有 total_assets、inventory、cash_equivalent、net_accts_receivable、net_fixed_assets、short_term_loans、long_term_loans 等；预收/合同负债/应付/在建工程等需全字段核验或补字段。原 M0/M1 统一按 M1 施工。 | 已裁决 A：先核验 bs/ALL 全字段并 raw→matrix |
| FORECAST_NP_YOY_FY2 | FORECAST_NP_YOY_FY2 | GoGoal raw 有 FY2 字段，需建 matrix | GoGoal FIELD_INDEX 已定位 con_np_yoy；当前 consensus matrix 只有 FY1/OR 等候选，缺 FY2 NP YoY 标准矩阵。 | 已裁决 A：从 GoGoal raw 构建 FY2 con_np_yoy matrix |
| FUND_MKTCAP_CHG | FUND_MKTCAP_CHG | Gild 基金持仓 raw 可转 matrix | Gild raw 有 fund portfolio detail，现有基金 matrix 非旧版“偏股/股票/灵活配置基金前十大持仓数量变化*季度均价”口径。 | 已裁决 A：从 Gild fund raw 构建旧版持仓变化市值 matrix |
| GPM_Q | GPM_Q | RQ raw fin / factor 有盈利能力替代，需建 matrix | RQ raw fin/factor 有 roe、roe_cut、gross_profit、total_assets、gross_profit_margin_ttm、return_on_asset_net_profit_ttm；季度口径需 raw/factor→matrix。 | 已裁决 A：raw/factor→matrix 后严格实现 |
| GPM_Q_DELTA | GPM_Q | RQ raw fin / factor 有盈利能力替代，需建 matrix | RQ raw fin/factor 有 roe、roe_cut、gross_profit、total_assets、gross_profit_margin_ttm、return_on_asset_net_profit_ttm；季度口径需 raw/factor→matrix。 | 已裁决 A：raw/factor→matrix 后严格实现 |
| GPM_Q_DELTA_Q | GPM_Q | RQ raw fin / factor 有盈利能力替代，需建 matrix | RQ raw fin/factor 有 roe、roe_cut、gross_profit、total_assets、gross_profit_margin_ttm、return_on_asset_net_profit_ttm；季度口径需 raw/factor→matrix。 | 已裁决 A：raw/factor→matrix 后严格实现 |
| GPM_Q_QOQ | GPM_Q | RQ raw fin / factor 有盈利能力替代，需建 matrix | RQ raw fin/factor 有 roe、roe_cut、gross_profit、total_assets、gross_profit_margin_ttm、return_on_asset_net_profit_ttm；季度口径需 raw/factor→matrix。 | 已裁决 A：raw/factor→matrix 后严格实现 |
| GPM_Q_YOY | GPM_Q | RQ raw fin / factor 有盈利能力替代，需建 matrix | RQ raw fin/factor 有 roe、roe_cut、gross_profit、total_assets、gross_profit_margin_ttm、return_on_asset_net_profit_ttm；季度口径需 raw/factor→matrix。 | 已裁决 A：raw/factor→matrix 后严格实现 |
| GPM_Q_YOY_DELTA_Q | GPM_Q | RQ raw fin / factor 有盈利能力替代，需建 matrix | RQ raw fin/factor 有 roe、roe_cut、gross_profit、total_assets、gross_profit_margin_ttm、return_on_asset_net_profit_ttm；季度口径需 raw/factor→matrix。 | 已裁决 A：raw/factor→matrix 后严格实现 |
| GPM_Q_YOY_QOQ | GPM_Q | RQ raw fin / factor 有盈利能力替代，需建 matrix | RQ raw fin/factor 有 roe、roe_cut、gross_profit、total_assets、gross_profit_margin_ttm、return_on_asset_net_profit_ttm；季度口径需 raw/factor→matrix。 | 已裁决 A：raw/factor→matrix 后严格实现 |
| HOLDER_NUMBER_INCREASE | HOLDER_NUMBER_INCREASE | RQ raw 已有股东户数字段，需建/复核 matrix | RQ raw: cn_cs_holder_number 有 share_holders、a_share_holders、avg_* 字段；虽非 fin/factor，但可由 RQ raw 构建，原 M0A 改入 M1。 | 已裁决 A：用总股东户数复刻 |
| HOLDER_NUMBER_INCREASE_QS | HOLDER_NUMBER_INCREASE_QS | RQ raw 已有股东户数字段，需建/复核 matrix | RQ raw: cn_cs_holder_number 有 share_holders、a_share_holders、avg_* 字段；虽非 fin/factor，但可由 RQ raw 构建，原 M0A 改入 M1。 | 已裁决 A：用总股东户数复刻 |
| IDOA | IDOA | RQ raw fin 有资产负债字段候选，需补字段并建 matrix | RQ raw fin bs/ALL 有 total_assets、inventory、cash_equivalent、net_accts_receivable、net_fixed_assets、short_term_loans、long_term_loans 等；预收/合同负债/应付/在建工程等需全字段核验或补字段。原 M0/M1 统一按 M1 施工。 | 已裁决 A：先核验 bs/ALL 全字段并 raw→matrix |
| INV | INV | RQ raw fin 有资产负债字段候选，需补字段并建 matrix | RQ raw fin bs/ALL 有 total_assets、inventory、cash_equivalent、net_accts_receivable、net_fixed_assets、short_term_loans、long_term_loans 等；预收/合同负债/应付/在建工程等需全字段核验或补字段。原 M0/M1 统一按 M1 施工。 | 已裁决 A：先核验 bs/ALL 全字段并 raw→matrix |
| NET_CASH_Q | NET_CASH_Q | RQ raw fin / factor 有经营现金流替代，需建 matrix | RQ raw fin: cf/ALL cash_flow_from_operating_activities；RQ factor: cash_flow_from_operating_activities_mrq_0 及 ttm 候选。原 M0 改入 M1。 | 已裁决 A：raw/factor→matrix 后严格实现 |
| NET_CASH_Q_DELTA | NET_CASH_Q | RQ raw fin / factor 有经营现金流替代，需建 matrix | RQ raw fin: cf/ALL cash_flow_from_operating_activities；RQ factor: cash_flow_from_operating_activities_mrq_0 及 ttm 候选。原 M0 改入 M1。 | 已裁决 A：raw/factor→matrix 后严格实现 |
| NET_CASH_Q_DELTA_Q | NET_CASH_Q | RQ raw fin / factor 有经营现金流替代，需建 matrix | RQ raw fin: cf/ALL cash_flow_from_operating_activities；RQ factor: cash_flow_from_operating_activities_mrq_0 及 ttm 候选。原 M0 改入 M1。 | 已裁决 A：raw/factor→matrix 后严格实现 |
| NET_CASH_Q_QOQ | NET_CASH_Q | RQ raw fin / factor 有经营现金流替代，需建 matrix | RQ raw fin: cf/ALL cash_flow_from_operating_activities；RQ factor: cash_flow_from_operating_activities_mrq_0 及 ttm 候选。原 M0 改入 M1。 | 已裁决 A：raw/factor→matrix 后严格实现 |
| NET_CASH_Q_YOY | NET_CASH_Q | RQ raw fin / factor 有经营现金流替代，需建 matrix | RQ raw fin: cf/ALL cash_flow_from_operating_activities；RQ factor: cash_flow_from_operating_activities_mrq_0 及 ttm 候选。原 M0 改入 M1。 | 已裁决 A：raw/factor→matrix 后严格实现 |
| NET_CASH_Q_YOY_DELTA_Q | NET_CASH_Q | RQ raw fin / factor 有经营现金流替代，需建 matrix | RQ raw fin: cf/ALL cash_flow_from_operating_activities；RQ factor: cash_flow_from_operating_activities_mrq_0 及 ttm 候选。原 M0 改入 M1。 | 已裁决 A：raw/factor→matrix 后严格实现 |
| NET_CASH_Q_YOY_QOQ | NET_CASH_Q | RQ raw fin / factor 有经营现金流替代，需建 matrix | RQ raw fin: cf/ALL cash_flow_from_operating_activities；RQ factor: cash_flow_from_operating_activities_mrq_0 及 ttm 候选。原 M0 改入 M1。 | 已裁决 A：raw/factor→matrix 后严格实现 |
| NET_CASH_TTM | NET_CASH_TTM | RQ raw fin / factor 有经营现金流替代，需建 matrix | RQ raw fin: cf/ALL cash_flow_from_operating_activities；RQ factor: cash_flow_from_operating_activities_mrq_0 及 ttm 候选。原 M0 改入 M1。 | 已裁决 A：raw/factor→matrix 后严格实现 |
| NET_CASH_TTM_DELTA | NET_CASH_TTM | RQ raw fin / factor 有经营现金流替代，需建 matrix | RQ raw fin: cf/ALL cash_flow_from_operating_activities；RQ factor: cash_flow_from_operating_activities_mrq_0 及 ttm 候选。原 M0 改入 M1。 | 已裁决 A：raw/factor→matrix 后严格实现 |
| NET_CASH_TTM_DELTA_Q | NET_CASH_TTM | RQ raw fin / factor 有经营现金流替代，需建 matrix | RQ raw fin: cf/ALL cash_flow_from_operating_activities；RQ factor: cash_flow_from_operating_activities_mrq_0 及 ttm 候选。原 M0 改入 M1。 | 已裁决 A：raw/factor→matrix 后严格实现 |
| NET_CASH_TTM_QOQ | NET_CASH_TTM | RQ raw fin / factor 有经营现金流替代，需建 matrix | RQ raw fin: cf/ALL cash_flow_from_operating_activities；RQ factor: cash_flow_from_operating_activities_mrq_0 及 ttm 候选。原 M0 改入 M1。 | 已裁决 A：raw/factor→matrix 后严格实现 |
| NET_CASH_TTM_YOY | NET_CASH_TTM | RQ raw fin / factor 有经营现金流替代，需建 matrix | RQ raw fin: cf/ALL cash_flow_from_operating_activities；RQ factor: cash_flow_from_operating_activities_mrq_0 及 ttm 候选。原 M0 改入 M1。 | 已裁决 A：raw/factor→matrix 后严格实现 |
| NET_CASH_TTM_YOY_DELTA_Q | NET_CASH_TTM | RQ raw fin / factor 有经营现金流替代，需建 matrix | RQ raw fin: cf/ALL cash_flow_from_operating_activities；RQ factor: cash_flow_from_operating_activities_mrq_0 及 ttm 候选。原 M0 改入 M1。 | 已裁决 A：raw/factor→matrix 后严格实现 |
| NET_CASH_TTM_YOY_QOQ | NET_CASH_TTM | RQ raw fin / factor 有经营现金流替代，需建 matrix | RQ raw fin: cf/ALL cash_flow_from_operating_activities；RQ factor: cash_flow_from_operating_activities_mrq_0 及 ttm 候选。原 M0 改入 M1。 | 已裁决 A：raw/factor→matrix 后严格实现 |
| NET_CASH_YTD | NET_CASH_YTD | RQ raw fin / factor 有经营现金流替代，需建 matrix | RQ raw fin: cf/ALL cash_flow_from_operating_activities；RQ factor: cash_flow_from_operating_activities_mrq_0 及 ttm 候选。原 M0 改入 M1。 | 已裁决 A：raw/factor→matrix 后严格实现 |
| NET_CASH_YTD_DELTA | NET_CASH_YTD | RQ raw fin / factor 有经营现金流替代，需建 matrix | RQ raw fin: cf/ALL cash_flow_from_operating_activities；RQ factor: cash_flow_from_operating_activities_mrq_0 及 ttm 候选。原 M0 改入 M1。 | 已裁决 A：raw/factor→matrix 后严格实现 |
| NET_CASH_YTD_DELTA_Q | NET_CASH_YTD | RQ raw fin / factor 有经营现金流替代，需建 matrix | RQ raw fin: cf/ALL cash_flow_from_operating_activities；RQ factor: cash_flow_from_operating_activities_mrq_0 及 ttm 候选。原 M0 改入 M1。 | 已裁决 A：raw/factor→matrix 后严格实现 |
| NET_CASH_YTD_QOQ | NET_CASH_YTD | RQ raw fin / factor 有经营现金流替代，需建 matrix | RQ raw fin: cf/ALL cash_flow_from_operating_activities；RQ factor: cash_flow_from_operating_activities_mrq_0 及 ttm 候选。原 M0 改入 M1。 | 已裁决 A：raw/factor→matrix 后严格实现 |
| NET_CASH_YTD_YOY | NET_CASH_YTD | RQ raw fin / factor 有经营现金流替代，需建 matrix | RQ raw fin: cf/ALL cash_flow_from_operating_activities；RQ factor: cash_flow_from_operating_activities_mrq_0 及 ttm 候选。原 M0 改入 M1。 | 已裁决 A：raw/factor→matrix 后严格实现 |
| NET_CASH_YTD_YOY_DELTA_Q | NET_CASH_YTD | RQ raw fin / factor 有经营现金流替代，需建 matrix | RQ raw fin: cf/ALL cash_flow_from_operating_activities；RQ factor: cash_flow_from_operating_activities_mrq_0 及 ttm 候选。原 M0 改入 M1。 | 已裁决 A：raw/factor→matrix 后严格实现 |
| NET_CASH_YTD_YOY_QOQ | NET_CASH_YTD | RQ raw fin / factor 有经营现金流替代，需建 matrix | RQ raw fin: cf/ALL cash_flow_from_operating_activities；RQ factor: cash_flow_from_operating_activities_mrq_0 及 ttm 候选。原 M0 改入 M1。 | 已裁决 A：raw/factor→matrix 后严格实现 |
| NP2_Q_YOY | NP2_Q_YOY | RQ raw fin / factor 有净利替代，需建 matrix | RQ raw fin: adjusted_net_profit、net_profit_parent_company、net_profitTTM、np_parent_company_ownersTTM、non_recurring_pnl；RQ factor: net_profit_parent_company_mrq_0/ttm_0。原 M0/M0A 改入 M1。 | 已裁决 A：用扣非归母口径复刻 |
| NPM_Q | NPM_Q | RQ raw fin / factor 有净利率替代，需建 matrix | RQ raw fin 可用 adjusted_net_profit / operating_revenue 构造扣非净利率；RQ factor 有 net_profit_margin_ttm，但非扣非口径。原 M0/M0A 改入 M1。 | 已裁决 A：用 RQ raw 扣非净利/营收构造 |
| NPM_Q_DELTA | NPM_Q | RQ raw fin / factor 有净利率替代，需建 matrix | RQ raw fin 可用 adjusted_net_profit / operating_revenue 构造扣非净利率；RQ factor 有 net_profit_margin_ttm，但非扣非口径。原 M0/M0A 改入 M1。 | 已裁决 A：用 RQ raw 扣非净利/营收构造 |
| NPM_Q_DELTA_Q | NPM_Q | RQ raw fin / factor 有净利率替代，需建 matrix | RQ raw fin 可用 adjusted_net_profit / operating_revenue 构造扣非净利率；RQ factor 有 net_profit_margin_ttm，但非扣非口径。原 M0/M0A 改入 M1。 | 已裁决 A：用 RQ raw 扣非净利/营收构造 |
| NPM_Q_QOQ | NPM_Q | RQ raw fin / factor 有净利率替代，需建 matrix | RQ raw fin 可用 adjusted_net_profit / operating_revenue 构造扣非净利率；RQ factor 有 net_profit_margin_ttm，但非扣非口径。原 M0/M0A 改入 M1。 | 已裁决 A：用 RQ raw 扣非净利/营收构造 |
| NPM_Q_YOY | NPM_Q | RQ raw fin / factor 有净利率替代，需建 matrix | RQ raw fin 可用 adjusted_net_profit / operating_revenue 构造扣非净利率；RQ factor 有 net_profit_margin_ttm，但非扣非口径。原 M0/M0A 改入 M1。 | 已裁决 A：用 RQ raw 扣非净利/营收构造 |
| NPM_Q_YOY_DELTA_Q | NPM_Q | RQ raw fin / factor 有净利率替代，需建 matrix | RQ raw fin 可用 adjusted_net_profit / operating_revenue 构造扣非净利率；RQ factor 有 net_profit_margin_ttm，但非扣非口径。原 M0/M0A 改入 M1。 | 已裁决 A：用 RQ raw 扣非净利/营收构造 |
| NPM_Q_YOY_QOQ | NPM_Q | RQ raw fin / factor 有净利率替代，需建 matrix | RQ raw fin 可用 adjusted_net_profit / operating_revenue 构造扣非净利率；RQ factor 有 net_profit_margin_ttm，但非扣非口径。原 M0/M0A 改入 M1。 | 已裁决 A：用 RQ raw 扣非净利/营收构造 |
| NPM_TTM | NPM_TTM | RQ raw fin / factor 有净利率替代，需建 matrix | RQ raw fin 可用 adjusted_net_profit / operating_revenue 构造扣非净利率；RQ factor 有 net_profit_margin_ttm，但非扣非口径。原 M0/M0A 改入 M1。 | 已裁决 A：用 RQ raw 扣非净利/营收构造 |
| NPM_TTM_DELTA | NPM_TTM | RQ raw fin / factor 有净利率替代，需建 matrix | RQ raw fin 可用 adjusted_net_profit / operating_revenue 构造扣非净利率；RQ factor 有 net_profit_margin_ttm，但非扣非口径。原 M0/M0A 改入 M1。 | 已裁决 A：用 RQ raw 扣非净利/营收构造 |
| NPM_TTM_DELTA_Q | NPM_TTM | RQ raw fin / factor 有净利率替代，需建 matrix | RQ raw fin 可用 adjusted_net_profit / operating_revenue 构造扣非净利率；RQ factor 有 net_profit_margin_ttm，但非扣非口径。原 M0/M0A 改入 M1。 | 已裁决 A：用 RQ raw 扣非净利/营收构造 |
| NPM_TTM_QOQ | NPM_TTM | RQ raw fin / factor 有净利率替代，需建 matrix | RQ raw fin 可用 adjusted_net_profit / operating_revenue 构造扣非净利率；RQ factor 有 net_profit_margin_ttm，但非扣非口径。原 M0/M0A 改入 M1。 | 已裁决 A：用 RQ raw 扣非净利/营收构造 |
| NPM_TTM_YOY | NPM_TTM | RQ raw fin / factor 有净利率替代，需建 matrix | RQ raw fin 可用 adjusted_net_profit / operating_revenue 构造扣非净利率；RQ factor 有 net_profit_margin_ttm，但非扣非口径。原 M0/M0A 改入 M1。 | 已裁决 A：用 RQ raw 扣非净利/营收构造 |
| NPM_TTM_YOY_DELTA_Q | NPM_TTM | RQ raw fin / factor 有净利率替代，需建 matrix | RQ raw fin 可用 adjusted_net_profit / operating_revenue 构造扣非净利率；RQ factor 有 net_profit_margin_ttm，但非扣非口径。原 M0/M0A 改入 M1。 | 已裁决 A：用 RQ raw 扣非净利/营收构造 |
| NPM_TTM_YOY_QOQ | NPM_TTM | RQ raw fin / factor 有净利率替代，需建 matrix | RQ raw fin 可用 adjusted_net_profit / operating_revenue 构造扣非净利率；RQ factor 有 net_profit_margin_ttm，但非扣非口径。原 M0/M0A 改入 M1。 | 已裁决 A：用 RQ raw 扣非净利/营收构造 |
| NP_ADJUST | NP_ADJUST | GoGoal raw 有调整率，需建 matrix | GoGoal raw 有 np_adjust_rate 与 forecast_np，可按旧逻辑构建最近 1 月一致预期调整率。 | 已裁决 A：raw→matrix 后严格实现 |
| NP_G_LOG_OLS_RESID | NP_G_LOG_OLS_RESID | RQ raw fin / factor 有候选字段，需建 matrix | RQ raw fin: cn_cs_fin/is/ALL、bs/ALL、cf/ALL；RQ factor: cn_cs_factor_financial_1d / profitability_1d / valuation_1d。需先 raw/factor→matrix，再施工因子。 原 M0/M0A 改入 M1。 | 已裁决 A：raw/factor→matrix 后施工 |
| NP_Q | NP_Q | RQ raw fin / factor 有净利替代，需建 matrix | RQ raw fin: adjusted_net_profit、net_profit_parent_company、net_profitTTM、np_parent_company_ownersTTM、non_recurring_pnl；RQ factor: net_profit_parent_company_mrq_0/ttm_0。原 M0/M0A 改入 M1。 | 已裁决 A：用扣非归母口径复刻 |
| NP_Q_DELTA | NP_Q | RQ raw fin / factor 有净利替代，需建 matrix | RQ raw fin: adjusted_net_profit、net_profit_parent_company、net_profitTTM、np_parent_company_ownersTTM、non_recurring_pnl；RQ factor: net_profit_parent_company_mrq_0/ttm_0。原 M0/M0A 改入 M1。 | 已裁决 A：用扣非归母口径复刻 |
| NP_Q_DELTA_Q | NP_Q | RQ raw fin / factor 有净利替代，需建 matrix | RQ raw fin: adjusted_net_profit、net_profit_parent_company、net_profitTTM、np_parent_company_ownersTTM、non_recurring_pnl；RQ factor: net_profit_parent_company_mrq_0/ttm_0。原 M0/M0A 改入 M1。 | 已裁决 A：用扣非归母口径复刻 |
| NP_Q_QOQ | NP_Q | RQ raw fin / factor 有净利替代，需建 matrix | RQ raw fin: adjusted_net_profit、net_profit_parent_company、net_profitTTM、np_parent_company_ownersTTM、non_recurring_pnl；RQ factor: net_profit_parent_company_mrq_0/ttm_0。原 M0/M0A 改入 M1。 | 已裁决 A：用扣非归母口径复刻 |
| NP_Q_YOY | NP_Q | RQ raw fin / factor 有净利替代，需建 matrix | RQ raw fin: adjusted_net_profit、net_profit_parent_company、net_profitTTM、np_parent_company_ownersTTM、non_recurring_pnl；RQ factor: net_profit_parent_company_mrq_0/ttm_0。原 M0/M0A 改入 M1。 | 已裁决 A：用扣非归母口径复刻 |
| NP_Q_YOY_DELTA_Q | NP_Q | RQ raw fin / factor 有净利替代，需建 matrix | RQ raw fin: adjusted_net_profit、net_profit_parent_company、net_profitTTM、np_parent_company_ownersTTM、non_recurring_pnl；RQ factor: net_profit_parent_company_mrq_0/ttm_0。原 M0/M0A 改入 M1。 | 已裁决 A：用扣非归母口径复刻 |
| NP_Q_YOY_QOQ | NP_Q | RQ raw fin / factor 有净利替代，需建 matrix | RQ raw fin: adjusted_net_profit、net_profit_parent_company、net_profitTTM、np_parent_company_ownersTTM、non_recurring_pnl；RQ factor: net_profit_parent_company_mrq_0/ttm_0。原 M0/M0A 改入 M1。 | 已裁决 A：用扣非归母口径复刻 |
| NP_Q_AVGADJ_ACCELERATION | NP_Q_AVGADJ_ACCELERATION | RQ raw fin / factor 有净利序列，需建 matrix | RQ raw fin: adjusted_net_profit、net_profit_parent_company、net_profitTTM、np_parent_company_ownersTTM、non_recurring_pnl；RQ factor: net_profit_parent_company_mrq_0/ttm_0、net_profit_growth_ratio_ttm。原 M0A 改入 M1。 | 已裁决 A：用扣非/归母口径按旧公式施工 |
| NP_Q_AVGADJ_ACCELERATION2 | NP_Q_AVGADJ_ACCELERATION2 | RQ raw fin / factor 有净利序列，需建 matrix | RQ raw fin: adjusted_net_profit、net_profit_parent_company、net_profitTTM、np_parent_company_ownersTTM、non_recurring_pnl；RQ factor: net_profit_parent_company_mrq_0/ttm_0、net_profit_growth_ratio_ttm。原 M0A 改入 M1。 | 已裁决 A：用扣非/归母口径按旧公式施工 |
| NP_Q_STDADJ_ACCELERATION | NP_Q_STDADJ_ACCELERATION | RQ raw fin / factor 有净利序列，需建 matrix | RQ raw fin: adjusted_net_profit、net_profit_parent_company、net_profitTTM、np_parent_company_ownersTTM、non_recurring_pnl；RQ factor: net_profit_parent_company_mrq_0/ttm_0、net_profit_growth_ratio_ttm。原 M0A 改入 M1。 | 已裁决 A：用扣非/归母口径按旧公式施工 |
| NP_Q_STDADJ_ACCELERATION2 | NP_Q_STDADJ_ACCELERATION2 | RQ raw fin / factor 有净利序列，需建 matrix | RQ raw fin: adjusted_net_profit、net_profit_parent_company、net_profitTTM、np_parent_company_ownersTTM、non_recurring_pnl；RQ factor: net_profit_parent_company_mrq_0/ttm_0、net_profit_growth_ratio_ttm。原 M0A 改入 M1。 | 已裁决 A：用扣非/归母口径按旧公式施工 |
| NP_Q_STDADJ_PBADJ_ACCELERATION | NP_Q_STDADJ_PBADJ_ACCELERATION | RQ raw fin / factor 有净利序列，需建 matrix | RQ raw fin: adjusted_net_profit、net_profit_parent_company、net_profitTTM、np_parent_company_ownersTTM、non_recurring_pnl；RQ factor: net_profit_parent_company_mrq_0/ttm_0、net_profit_growth_ratio_ttm。原 M0A 改入 M1。 | 已裁决 A：用扣非/归母口径按旧公式施工 |
| NP_Q_YOY_QOQ2 | NP_Q_YOY_QOQ2 | RQ raw fin / factor 有净利序列，需建 matrix | RQ raw fin: adjusted_net_profit、net_profit_parent_company、net_profitTTM、np_parent_company_ownersTTM、non_recurring_pnl；RQ factor: net_profit_parent_company_mrq_0/ttm_0、net_profit_growth_ratio_ttm。原 M0A 改入 M1。 | 已裁决 A：用扣非/归母口径按旧公式施工 |
| NP_Q_YOY_QOQ3 | NP_Q_YOY_QOQ3 | RQ raw fin / factor 有净利序列，需建 matrix | RQ raw fin: adjusted_net_profit、net_profit_parent_company、net_profitTTM、np_parent_company_ownersTTM、non_recurring_pnl；RQ factor: net_profit_parent_company_mrq_0/ttm_0、net_profit_growth_ratio_ttm。原 M0A 改入 M1。 | 已裁决 A：用扣非/归母口径按旧公式施工 |
| NP_Q_YOY_STB_2Y | NP_Q_YOY_STB_2Y | RQ raw fin / factor 有净利序列，需建 matrix | RQ raw fin: adjusted_net_profit、net_profit_parent_company、net_profitTTM、np_parent_company_ownersTTM、non_recurring_pnl；RQ factor: net_profit_parent_company_mrq_0/ttm_0、net_profit_growth_ratio_ttm。原 M0A 改入 M1。 | 已裁决 A：用扣非/归母口径按旧公式施工 |
| NP_TTM | NP_TTM | RQ raw fin / factor 有净利替代，需建 matrix | RQ raw fin: adjusted_net_profit、net_profit_parent_company、net_profitTTM、np_parent_company_ownersTTM、non_recurring_pnl；RQ factor: net_profit_parent_company_mrq_0/ttm_0。原 M0/M0A 改入 M1。 | 已裁决 A：用扣非归母口径复刻 |
| NP_TTM_DELTA | NP_TTM | RQ raw fin / factor 有净利替代，需建 matrix | RQ raw fin: adjusted_net_profit、net_profit_parent_company、net_profitTTM、np_parent_company_ownersTTM、non_recurring_pnl；RQ factor: net_profit_parent_company_mrq_0/ttm_0。原 M0/M0A 改入 M1。 | 已裁决 A：用扣非归母口径复刻 |
| NP_TTM_DELTA_Q | NP_TTM | RQ raw fin / factor 有净利替代，需建 matrix | RQ raw fin: adjusted_net_profit、net_profit_parent_company、net_profitTTM、np_parent_company_ownersTTM、non_recurring_pnl；RQ factor: net_profit_parent_company_mrq_0/ttm_0。原 M0/M0A 改入 M1。 | 已裁决 A：用扣非归母口径复刻 |
| NP_TTM_QOQ | NP_TTM | RQ raw fin / factor 有净利替代，需建 matrix | RQ raw fin: adjusted_net_profit、net_profit_parent_company、net_profitTTM、np_parent_company_ownersTTM、non_recurring_pnl；RQ factor: net_profit_parent_company_mrq_0/ttm_0。原 M0/M0A 改入 M1。 | 已裁决 A：用扣非归母口径复刻 |
| NP_TTM_YOY | NP_TTM | RQ raw fin / factor 有净利替代，需建 matrix | RQ raw fin: adjusted_net_profit、net_profit_parent_company、net_profitTTM、np_parent_company_ownersTTM、non_recurring_pnl；RQ factor: net_profit_parent_company_mrq_0/ttm_0。原 M0/M0A 改入 M1。 | 已裁决 A：用扣非归母口径复刻 |
| NP_TTM_YOY_DELTA_Q | NP_TTM | RQ raw fin / factor 有净利替代，需建 matrix | RQ raw fin: adjusted_net_profit、net_profit_parent_company、net_profitTTM、np_parent_company_ownersTTM、non_recurring_pnl；RQ factor: net_profit_parent_company_mrq_0/ttm_0。原 M0/M0A 改入 M1。 | 已裁决 A：用扣非归母口径复刻 |
| NP_TTM_YOY_QOQ | NP_TTM | RQ raw fin / factor 有净利替代，需建 matrix | RQ raw fin: adjusted_net_profit、net_profit_parent_company、net_profitTTM、np_parent_company_ownersTTM、non_recurring_pnl；RQ factor: net_profit_parent_company_mrq_0/ttm_0。原 M0/M0A 改入 M1。 | 已裁决 A：用扣非归母口径复刻 |
| NP_TTM_ACCELERATION | NP_TTM_ACCELERATION | RQ raw fin / factor 有净利序列，需建 matrix | RQ raw fin: adjusted_net_profit、net_profit_parent_company、net_profitTTM、np_parent_company_ownersTTM、non_recurring_pnl；RQ factor: net_profit_parent_company_mrq_0/ttm_0、net_profit_growth_ratio_ttm。原 M0A 改入 M1。 | 已裁决 A：用扣非/归母口径按旧公式施工 |
| NP_TTM_ACCELERATION2 | NP_TTM_ACCELERATION2 | RQ raw fin / factor 有净利序列，需建 matrix | RQ raw fin: adjusted_net_profit、net_profit_parent_company、net_profitTTM、np_parent_company_ownersTTM、non_recurring_pnl；RQ factor: net_profit_parent_company_mrq_0/ttm_0、net_profit_growth_ratio_ttm。原 M0A 改入 M1。 | 已裁决 A：用扣非/归母口径按旧公式施工 |
| NP_TTM_ACCELERATION3 | NP_TTM_ACCELERATION3 | RQ raw fin / factor 有净利序列，需建 matrix | RQ raw fin: adjusted_net_profit、net_profit_parent_company、net_profitTTM、np_parent_company_ownersTTM、non_recurring_pnl；RQ factor: net_profit_parent_company_mrq_0/ttm_0、net_profit_growth_ratio_ttm。原 M0A 改入 M1。 | 已裁决 A：用扣非/归母口径按旧公式施工 |
| NP_TTM_AVGADJ_ACCELERATION | NP_TTM_AVGADJ_ACCELERATION | RQ raw fin / factor 有净利序列，需建 matrix | RQ raw fin: adjusted_net_profit、net_profit_parent_company、net_profitTTM、np_parent_company_ownersTTM、non_recurring_pnl；RQ factor: net_profit_parent_company_mrq_0/ttm_0、net_profit_growth_ratio_ttm。原 M0A 改入 M1。 | 已裁决 A：用扣非/归母口径按旧公式施工 |
| NP_TTM_AVGADJ_ACCELERATION2 | NP_TTM_AVGADJ_ACCELERATION2 | RQ raw fin / factor 有净利序列，需建 matrix | RQ raw fin: adjusted_net_profit、net_profit_parent_company、net_profitTTM、np_parent_company_ownersTTM、non_recurring_pnl；RQ factor: net_profit_parent_company_mrq_0/ttm_0、net_profit_growth_ratio_ttm。原 M0A 改入 M1。 | 已裁决 A：用扣非/归母口径按旧公式施工 |
| NP_TTM_STDADJ_ACCELERATION | NP_TTM_STDADJ_ACCELERATION | RQ raw fin / factor 有净利序列，需建 matrix | RQ raw fin: adjusted_net_profit、net_profit_parent_company、net_profitTTM、np_parent_company_ownersTTM、non_recurring_pnl；RQ factor: net_profit_parent_company_mrq_0/ttm_0、net_profit_growth_ratio_ttm。原 M0A 改入 M1。 | 已裁决 A：用扣非/归母口径按旧公式施工 |
| NP_TTM_STDADJ_ACCELERATION2 | NP_TTM_STDADJ_ACCELERATION2 | RQ raw fin / factor 有净利序列，需建 matrix | RQ raw fin: adjusted_net_profit、net_profit_parent_company、net_profitTTM、np_parent_company_ownersTTM、non_recurring_pnl；RQ factor: net_profit_parent_company_mrq_0/ttm_0、net_profit_growth_ratio_ttm。原 M0A 改入 M1。 | 已裁决 A：用扣非/归母口径按旧公式施工 |
| NP_TTM_YOY_STB_2Y | NP_TTM_YOY_STB_2Y | RQ raw fin / factor 有净利序列，需建 matrix | RQ raw fin: adjusted_net_profit、net_profit_parent_company、net_profitTTM、np_parent_company_ownersTTM、non_recurring_pnl；RQ factor: net_profit_parent_company_mrq_0/ttm_0、net_profit_growth_ratio_ttm。原 M0A 改入 M1。 | 已裁决 A：用扣非/归母口径按旧公式施工 |
| NP_YTD | NP_YTD | RQ raw fin / factor 有净利替代，需建 matrix | RQ raw fin: adjusted_net_profit、net_profit_parent_company、net_profitTTM、np_parent_company_ownersTTM、non_recurring_pnl；RQ factor: net_profit_parent_company_mrq_0/ttm_0。原 M0/M0A 改入 M1。 | 已裁决 A：用扣非归母口径复刻 |
| NP_YTD_DELTA | NP_YTD | RQ raw fin / factor 有净利替代，需建 matrix | RQ raw fin: adjusted_net_profit、net_profit_parent_company、net_profitTTM、np_parent_company_ownersTTM、non_recurring_pnl；RQ factor: net_profit_parent_company_mrq_0/ttm_0。原 M0/M0A 改入 M1。 | 已裁决 A：用扣非归母口径复刻 |
| NP_YTD_DELTA_Q | NP_YTD | RQ raw fin / factor 有净利替代，需建 matrix | RQ raw fin: adjusted_net_profit、net_profit_parent_company、net_profitTTM、np_parent_company_ownersTTM、non_recurring_pnl；RQ factor: net_profit_parent_company_mrq_0/ttm_0。原 M0/M0A 改入 M1。 | 已裁决 A：用扣非归母口径复刻 |
| NP_YTD_QOQ | NP_YTD | RQ raw fin / factor 有净利替代，需建 matrix | RQ raw fin: adjusted_net_profit、net_profit_parent_company、net_profitTTM、np_parent_company_ownersTTM、non_recurring_pnl；RQ factor: net_profit_parent_company_mrq_0/ttm_0。原 M0/M0A 改入 M1。 | 已裁决 A：用扣非归母口径复刻 |
| NP_YTD_YOY | NP_YTD | RQ raw fin / factor 有净利替代，需建 matrix | RQ raw fin: adjusted_net_profit、net_profit_parent_company、net_profitTTM、np_parent_company_ownersTTM、non_recurring_pnl；RQ factor: net_profit_parent_company_mrq_0/ttm_0。原 M0/M0A 改入 M1。 | 已裁决 A：用扣非归母口径复刻 |
| NP_YTD_YOY_DELTA_Q | NP_YTD | RQ raw fin / factor 有净利替代，需建 matrix | RQ raw fin: adjusted_net_profit、net_profit_parent_company、net_profitTTM、np_parent_company_ownersTTM、non_recurring_pnl；RQ factor: net_profit_parent_company_mrq_0/ttm_0。原 M0/M0A 改入 M1。 | 已裁决 A：用扣非归母口径复刻 |
| NP_YTD_YOY_QOQ | NP_YTD | RQ raw fin / factor 有净利替代，需建 matrix | RQ raw fin: adjusted_net_profit、net_profit_parent_company、net_profitTTM、np_parent_company_ownersTTM、non_recurring_pnl；RQ factor: net_profit_parent_company_mrq_0/ttm_0。原 M0/M0A 改入 M1。 | 已裁决 A：用扣非归母口径复刻 |
| OP_Q | OP_Q | RQ raw fin / factor 有营业收入替代，需建 matrix | RQ raw fin: is/ALL operating_revenue、operating_revenueTTM；RQ factor: operating_revenue_mrq_0。原 M0 改入 M1。 | 已裁决 A：raw/factor→matrix 后严格实现 |
| OP_Q_DELTA | OP_Q | RQ raw fin / factor 有营业收入替代，需建 matrix | RQ raw fin: is/ALL operating_revenue、operating_revenueTTM；RQ factor: operating_revenue_mrq_0。原 M0 改入 M1。 | 已裁决 A：raw/factor→matrix 后严格实现 |
| OP_Q_DELTA_Q | OP_Q | RQ raw fin / factor 有营业收入替代，需建 matrix | RQ raw fin: is/ALL operating_revenue、operating_revenueTTM；RQ factor: operating_revenue_mrq_0。原 M0 改入 M1。 | 已裁决 A：raw/factor→matrix 后严格实现 |
| OP_Q_QOQ | OP_Q | RQ raw fin / factor 有营业收入替代，需建 matrix | RQ raw fin: is/ALL operating_revenue、operating_revenueTTM；RQ factor: operating_revenue_mrq_0。原 M0 改入 M1。 | 已裁决 A：raw/factor→matrix 后严格实现 |
| OP_Q_YOY | OP_Q | RQ raw fin / factor 有营业收入替代，需建 matrix | RQ raw fin: is/ALL operating_revenue、operating_revenueTTM；RQ factor: operating_revenue_mrq_0。原 M0 改入 M1。 | 已裁决 A：raw/factor→matrix 后严格实现 |
| OP_Q_YOY_DELTA_Q | OP_Q | RQ raw fin / factor 有营业收入替代，需建 matrix | RQ raw fin: is/ALL operating_revenue、operating_revenueTTM；RQ factor: operating_revenue_mrq_0。原 M0 改入 M1。 | 已裁决 A：raw/factor→matrix 后严格实现 |
| OP_Q_YOY_QOQ | OP_Q | RQ raw fin / factor 有营业收入替代，需建 matrix | RQ raw fin: is/ALL operating_revenue、operating_revenueTTM；RQ factor: operating_revenue_mrq_0。原 M0 改入 M1。 | 已裁决 A：raw/factor→matrix 后严格实现 |
| OP_Q_YOY_STB_2Y | OP_Q_YOY_STB_2Y | RQ raw fin / factor 有营收序列，需建 matrix | RQ raw fin: is/ALL operating_revenue、operating_revenueTTM；RQ factor: operating_revenue_mrq_0、operating_revenue_growth_ratio_lyr/ttm。原 M0A 改入 M1。 | 已裁决 A：raw/factor→matrix 后逐公式施工 |
| OP_TTM_ACCELERATION | OP_TTM_ACCELERATION | RQ raw fin / factor 有营收序列，需建 matrix | RQ raw fin: is/ALL operating_revenue、operating_revenueTTM；RQ factor: operating_revenue_mrq_0、operating_revenue_growth_ratio_lyr/ttm。原 M0A 改入 M1。 | 已裁决 A：raw/factor→matrix 后逐公式施工 |
| OP_TTM_ACCELERATION2 | OP_TTM_ACCELERATION2 | RQ raw fin / factor 有营收序列，需建 matrix | RQ raw fin: is/ALL operating_revenue、operating_revenueTTM；RQ factor: operating_revenue_mrq_0、operating_revenue_growth_ratio_lyr/ttm。原 M0A 改入 M1。 | 已裁决 A：raw/factor→matrix 后逐公式施工 |
| OP_TTM_ACCELERATION3 | OP_TTM_ACCELERATION3 | RQ raw fin / factor 有营收序列，需建 matrix | RQ raw fin: is/ALL operating_revenue、operating_revenueTTM；RQ factor: operating_revenue_mrq_0、operating_revenue_growth_ratio_lyr/ttm。原 M0A 改入 M1。 | 已裁决 A：raw/factor→matrix 后逐公式施工 |
| OP_TTM_YOY_STB_2Y | OP_TTM_YOY_STB_2Y | RQ raw fin / factor 有营收序列，需建 matrix | RQ raw fin: is/ALL operating_revenue、operating_revenueTTM；RQ factor: operating_revenue_mrq_0、operating_revenue_growth_ratio_lyr/ttm。原 M0A 改入 M1。 | 已裁决 A：raw/factor→matrix 后逐公式施工 |
| OP_YTD | OP_YTD | RQ raw fin / factor 有营业收入替代，需建 matrix | RQ raw fin: is/ALL operating_revenue、operating_revenueTTM；RQ factor: operating_revenue_mrq_0。原 M0 改入 M1。 | 已裁决 A：raw/factor→matrix 后严格实现 |
| OP_YTD_DELTA | OP_YTD | RQ raw fin / factor 有营业收入替代，需建 matrix | RQ raw fin: is/ALL operating_revenue、operating_revenueTTM；RQ factor: operating_revenue_mrq_0。原 M0 改入 M1。 | 已裁决 A：raw/factor→matrix 后严格实现 |
| OP_YTD_DELTA_Q | OP_YTD | RQ raw fin / factor 有营业收入替代，需建 matrix | RQ raw fin: is/ALL operating_revenue、operating_revenueTTM；RQ factor: operating_revenue_mrq_0。原 M0 改入 M1。 | 已裁决 A：raw/factor→matrix 后严格实现 |
| OP_YTD_QOQ | OP_YTD | RQ raw fin / factor 有营业收入替代，需建 matrix | RQ raw fin: is/ALL operating_revenue、operating_revenueTTM；RQ factor: operating_revenue_mrq_0。原 M0 改入 M1。 | 已裁决 A：raw/factor→matrix 后严格实现 |
| OP_YTD_YOY | OP_YTD | RQ raw fin / factor 有营业收入替代，需建 matrix | RQ raw fin: is/ALL operating_revenue、operating_revenueTTM；RQ factor: operating_revenue_mrq_0。原 M0 改入 M1。 | 已裁决 A：raw/factor→matrix 后严格实现 |
| OP_YTD_YOY_DELTA_Q | OP_YTD | RQ raw fin / factor 有营业收入替代，需建 matrix | RQ raw fin: is/ALL operating_revenue、operating_revenueTTM；RQ factor: operating_revenue_mrq_0。原 M0 改入 M1。 | 已裁决 A：raw/factor→matrix 后严格实现 |
| OP_YTD_YOY_QOQ | OP_YTD | RQ raw fin / factor 有营业收入替代，需建 matrix | RQ raw fin: is/ALL operating_revenue、operating_revenueTTM；RQ factor: operating_revenue_mrq_0。原 M0 改入 M1。 | 已裁决 A：raw/factor→matrix 后严格实现 |
| PB_ROE | PB_ROE | RQ raw fin / factor 有 ROE 与 PB 候选，需建 matrix | RQ raw fin/factor 有 roe、roe_cut、roe_yoy、pb_ratio_ttm/pb_ratio_lyr；需按旧季度/排序/回归流程构建 matrix。原 M0A 改入 M1。 | 已裁决 A：raw/factor→matrix 后施工 |
| PB_ROE2 | PB_ROE2 | RQ raw fin / factor 有 ROE 与 PB 候选，需建 matrix | RQ raw fin/factor 有 roe、roe_cut、roe_yoy、pb_ratio_ttm/pb_ratio_lyr；需按旧季度/排序/回归流程构建 matrix。原 M0A 改入 M1。 | 已裁决 A：raw/factor→matrix 后施工 |
| REAL_INVENTOR | REAL_INVENTOR | RQ raw fin 有资产负债字段候选，需补字段并建 matrix | RQ raw fin bs/ALL 有 total_assets、inventory、cash_equivalent、net_accts_receivable、net_fixed_assets、short_term_loans、long_term_loans 等；预收/合同负债/应付/在建工程等需全字段核验或补字段。原 M0/M1 统一按 M1 施工。 | 已裁决 A：先核验 bs/ALL 全字段并 raw→matrix |
| REAL_INVENTOR_TTM | REAL_INVENTOR_TTM | RQ raw fin 有资产负债字段候选，需补字段并建 matrix | RQ raw fin bs/ALL 有 total_assets、inventory、cash_equivalent、net_accts_receivable、net_fixed_assets、short_term_loans、long_term_loans 等；预收/合同负债/应付/在建工程等需全字段核验或补字段。原 M0/M1 统一按 M1 施工。 | 已裁决 A：先核验 bs/ALL 全字段并 raw→matrix |
| ROA_Q | ROA_Q | RQ raw fin / factor 有盈利能力替代，需建 matrix | RQ raw fin/factor 有 roe、roe_cut、gross_profit、total_assets、gross_profit_margin_ttm、return_on_asset_net_profit_ttm；季度口径需 raw/factor→matrix。 | 已裁决 A：raw/factor→matrix 后严格实现 |
| ROA_Q_DELTA | ROA_Q | RQ raw fin / factor 有盈利能力替代，需建 matrix | RQ raw fin/factor 有 roe、roe_cut、gross_profit、total_assets、gross_profit_margin_ttm、return_on_asset_net_profit_ttm；季度口径需 raw/factor→matrix。 | 已裁决 A：raw/factor→matrix 后严格实现 |
| ROA_Q_DELTA_Q | ROA_Q | RQ raw fin / factor 有盈利能力替代，需建 matrix | RQ raw fin/factor 有 roe、roe_cut、gross_profit、total_assets、gross_profit_margin_ttm、return_on_asset_net_profit_ttm；季度口径需 raw/factor→matrix。 | 已裁决 A：raw/factor→matrix 后严格实现 |
| ROA_Q_QOQ | ROA_Q | RQ raw fin / factor 有盈利能力替代，需建 matrix | RQ raw fin/factor 有 roe、roe_cut、gross_profit、total_assets、gross_profit_margin_ttm、return_on_asset_net_profit_ttm；季度口径需 raw/factor→matrix。 | 已裁决 A：raw/factor→matrix 后严格实现 |
| ROA_Q_YOY | ROA_Q | RQ raw fin / factor 有盈利能力替代，需建 matrix | RQ raw fin/factor 有 roe、roe_cut、gross_profit、total_assets、gross_profit_margin_ttm、return_on_asset_net_profit_ttm；季度口径需 raw/factor→matrix。 | 已裁决 A：raw/factor→matrix 后严格实现 |
| ROA_Q_YOY_DELTA_Q | ROA_Q | RQ raw fin / factor 有盈利能力替代，需建 matrix | RQ raw fin/factor 有 roe、roe_cut、gross_profit、total_assets、gross_profit_margin_ttm、return_on_asset_net_profit_ttm；季度口径需 raw/factor→matrix。 | 已裁决 A：raw/factor→matrix 后严格实现 |
| ROA_Q_YOY_QOQ | ROA_Q | RQ raw fin / factor 有盈利能力替代，需建 matrix | RQ raw fin/factor 有 roe、roe_cut、gross_profit、total_assets、gross_profit_margin_ttm、return_on_asset_net_profit_ttm；季度口径需 raw/factor→matrix。 | 已裁决 A：raw/factor→matrix 后严格实现 |
| ROE_DELTA_LOG_OLS_RESID | ROE_DELTA_LOG_OLS_RESID | RQ raw fin / factor 有 ROE 与 PB 候选，需建 matrix | RQ raw fin/factor 有 roe、roe_cut、roe_yoy、pb_ratio_ttm/pb_ratio_lyr；需按旧季度/排序/回归流程构建 matrix。原 M0A 改入 M1。 | 已裁决 A：raw/factor→matrix 后施工 |
| ROE_LOG_OLS_RESID | ROE_LOG_OLS_RESID | RQ raw fin / factor 有 ROE 与 PB 候选，需建 matrix | RQ raw fin/factor 有 roe、roe_cut、roe_yoy、pb_ratio_ttm/pb_ratio_lyr；需按旧季度/排序/回归流程构建 matrix。原 M0A 改入 M1。 | 已裁决 A：raw/factor→matrix 后施工 |
| ROE_PROTECTOR | ROE_PROTECTOR | RQ raw fin / factor 有 ROE 与 PB 候选，需建 matrix | RQ raw fin/factor 有 roe、roe_cut、roe_yoy、pb_ratio_ttm/pb_ratio_lyr；需按旧季度/排序/回归流程构建 matrix。原 M0A 改入 M1。 | 已裁决 A：raw/factor→matrix 后施工 |
| ROE_Q | ROE_Q | RQ raw fin / factor 有盈利能力替代，需建 matrix | RQ raw fin/factor 有 roe、roe_cut、gross_profit、total_assets、gross_profit_margin_ttm、return_on_asset_net_profit_ttm；季度口径需 raw/factor→matrix。 | 已裁决 A：raw/factor→matrix 后严格实现 |
| ROE_Q_DELTA | ROE_Q | RQ raw fin / factor 有盈利能力替代，需建 matrix | RQ raw fin/factor 有 roe、roe_cut、gross_profit、total_assets、gross_profit_margin_ttm、return_on_asset_net_profit_ttm；季度口径需 raw/factor→matrix。 | 已裁决 A：raw/factor→matrix 后严格实现 |
| ROE_Q_DELTA_Q | ROE_Q | RQ raw fin / factor 有盈利能力替代，需建 matrix | RQ raw fin/factor 有 roe、roe_cut、gross_profit、total_assets、gross_profit_margin_ttm、return_on_asset_net_profit_ttm；季度口径需 raw/factor→matrix。 | 已裁决 A：raw/factor→matrix 后严格实现 |
| ROE_Q_QOQ | ROE_Q | RQ raw fin / factor 有盈利能力替代，需建 matrix | RQ raw fin/factor 有 roe、roe_cut、gross_profit、total_assets、gross_profit_margin_ttm、return_on_asset_net_profit_ttm；季度口径需 raw/factor→matrix。 | 已裁决 A：raw/factor→matrix 后严格实现 |
| ROE_Q_YOY | ROE_Q | RQ raw fin / factor 有盈利能力替代，需建 matrix | RQ raw fin/factor 有 roe、roe_cut、gross_profit、total_assets、gross_profit_margin_ttm、return_on_asset_net_profit_ttm；季度口径需 raw/factor→matrix。 | 已裁决 A：raw/factor→matrix 后严格实现 |
| ROE_Q_YOY_DELTA_Q | ROE_Q | RQ raw fin / factor 有盈利能力替代，需建 matrix | RQ raw fin/factor 有 roe、roe_cut、gross_profit、total_assets、gross_profit_margin_ttm、return_on_asset_net_profit_ttm；季度口径需 raw/factor→matrix。 | 已裁决 A：raw/factor→matrix 后严格实现 |
| ROE_Q_YOY_QOQ | ROE_Q | RQ raw fin / factor 有盈利能力替代，需建 matrix | RQ raw fin/factor 有 roe、roe_cut、gross_profit、total_assets、gross_profit_margin_ttm、return_on_asset_net_profit_ttm；季度口径需 raw/factor→matrix。 | 已裁决 A：raw/factor→matrix 后严格实现 |
| ROE_RANK_STB_3Y | ROE_RANK_STB_3Y | RQ raw fin / factor 有基础序列候选，需建 matrix | RQ raw fin: cn_cs_fin/is/ALL、bs/ALL、cf/ALL；RQ factor: cn_cs_factor_financial_1d / profitability_1d / valuation_1d。需先 raw/factor→matrix，再施工因子。 原 M0A 改入 M1。 | 已裁决 A：raw/factor→matrix 后逐公式施工 |
| SUE | SUE | RQ raw fin 有净利 surprise 基础序列，需建 matrix | RQ raw fin: adjusted_net_profit、net_profit_parent_company、non_recurring_pnl；可重构旧 i_NI2_Q / i_NI_Q_YOY 类序列。原 M0A 改入 M1。 | 已裁决 A：按旧公式由 RQ 净利序列重构 |
| SUE_2ND | SUE_2ND | RQ raw fin 有净利 surprise 基础序列，需建 matrix | RQ raw fin: adjusted_net_profit、net_profit_parent_company、non_recurring_pnl；可重构旧 i_NI2_Q / i_NI_Q_YOY 类序列。原 M0A 改入 M1。 | 已裁决 A：按旧公式由 RQ 净利序列重构 |
| TAKEUP | TAKEUP | RQ raw fin 有资产负债字段候选，需补字段并建 matrix | RQ raw fin bs/ALL 有 total_assets、inventory、cash_equivalent、net_accts_receivable、net_fixed_assets、short_term_loans、long_term_loans 等；预收/合同负债/应付/在建工程等需全字段核验或补字段。原 M0/M1 统一按 M1 施工。 | 已裁决 A：先核验 bs/ALL 全字段并 raw→matrix |
| UEPERC | UEPERC | GoGoal raw+财报可复现，需建中间 matrix | 旧版用 GoGoal forecast_np 与实际净利润季报/YTD 推导未预期盈利百分比；预测字段来自 GoGoal，实际财报可改用 RQ raw fin。 | 已裁决 A：raw→matrix 后严格实现 |

### D1 需要补拉/补全数据源 raw（剩余 0；ROIC 14 项已完成，QFII matrix/factor 已接入）

| 因子 | 旧方法族 | 口径 | 可用数据/缺口 | 已裁决方案 |
|---|---|---|---|---|
| QFII_MKTCAP | QFII_MKTCAP | Gild 股东持股统计 raw→matrix→factor 已接入 | 旧版按 `HOLDERCATEGORY='QFII'` 聚合 `quantity`，实现未乘价格，实际是 QFII 持股数量口径。已构建 `gild_cn_eq_stock_holding_stat_qfiiholdings` 等 QFII 字段族 matrix；当前授权库无 `LC_STIBStockHoldingSt`，688/689 覆盖不完整。 | 已裁决 A：使用 Gild `StockHoldingSt` QFII 持股数量基础口径；字段族对比显示基础口径比 T 口径更贴近旧版 `quantity`，`QFII_MKTCAP` 已转 `replicable` |

### D2 Wind/指数/行业口径已裁决（15，全部 A）

| 因子 | 旧方法族 | 口径 | 可用数据/缺口 | 已裁决方案 |
|---|---|---|---|---|
| AOG | AOG | 已完成：严格 Wind 指数/公告旧源 | 已构建 Wind 000905.SH 指数开盘/昨收 matrix，并构建财报/快报/预告公告事件 matrix；factor.py 已接入。 | 已裁决 A：使用 Wind 旧源；不得用 RiceQuant/Gild B 方案替代。 |
| CMC | CMC | 已裁决 A：旧申万/Wind 行业口径 | 旧版依赖行业归属与行业收益。 | 已裁决 A：补齐旧申万/Wind 行业归属与行业收益源后施工；不得用 Gild 行业成分 B 方案替代。 |
| FORECAST_NP_YOY_FY1_WIND | FORECAST_NP_YOY_FY1_WIND | 已完成：本地 Wind rolling consensus | 旧版来自 Wind `AShareConsensusRollingData`。已导入 `cn_eq_stock_consensus_rolling` 全表 raw，并构建 `net_profit` 的 `YOY` / `YOY2` matrix。 | 已裁决 A：按旧脚本 SQL 事实源施工；FY1 用 `YOY` 锚定日期、取 `YOY2` 值。 |
| FORECAST_NP_YOY_FY2_WIND | FORECAST_NP_YOY_FY2_WIND | 已完成：本地 Wind rolling consensus | 旧版来自 Wind `AShareConsensusRollingData`。已导入 `cn_eq_stock_consensus_rolling` 全表 raw，并构建 `net_profit_yoy2` matrix。 | 已裁决 A：按旧脚本 SQL 事实源施工。 |
| FORECAST_OP_YOY_FY1_WIND | FORECAST_OP_YOY_FY1_WIND | 已完成：本地 Wind rolling consensus | 旧版来自 Wind `AShareConsensusRollingData`。已导入 `cn_eq_stock_consensus_rolling` 全表 raw，并构建 `est_oper_revenue` 的 `YOY` / `YOY2` matrix。 | 已裁决 A：按旧脚本 SQL 事实源施工；FY1 用 `YOY` 锚定日期、取 `YOY2` 值。 |
| FORECAST_OP_YOY_FY2_WIND | FORECAST_OP_YOY_FY2_WIND | 已完成：本地 Wind rolling consensus | 旧版来自 Wind `AShareConsensusRollingData`。已导入 `cn_eq_stock_consensus_rolling` 全表 raw，并构建 `est_oper_revenue_yoy2` matrix。 | 已裁决 A：按旧脚本 SQL 事实源施工。 |
| ICM | ICM | 已裁决 A：旧申万/Wind 行业收益 | 旧版依赖行业归属与行业收益。 | 已裁决 A：补齐旧申万/Wind 行业收益源后施工；不得用本地 B 方案替代。 |
| ICR | ICR | 已裁决 A：旧申万/Wind 行业收益 | 旧版依赖行业归属与行业收益。 | 已裁决 A：补齐旧申万/Wind 行业收益源后施工；不得用本地 B 方案替代。 |
| UMR_12M | UMR_12M | 已完成：保持 881001.WI/Wind 全 A 基准 | 已构建 Wind 全指数收盘 matrix，factor.py 按 `881001.WI` 切列后执行旧版风险调整动量公式。 | 已裁决 A：使用 Wind 881001.WI；不得用中证全指 B 方案替代。 |
| UMR_1M | UMR_1M | 已完成：保持 881001.WI/Wind 全 A 基准 | 已构建 Wind 全指数收盘 matrix，factor.py 按 `881001.WI` 切列后执行旧版风险调整动量公式。 | 已裁决 A：使用 Wind 881001.WI；不得用中证全指 B 方案替代。 |
| UMR_2M | UMR_2M | 已完成：保持 881001.WI/Wind 全 A 基准 | 已构建 Wind 全指数收盘 matrix，factor.py 按 `881001.WI` 切列后执行旧版风险调整动量公式。 | 已裁决 A：使用 Wind 881001.WI；不得用中证全指 B 方案替代。 |
| UMR_3M | UMR_3M | 已完成：保持 881001.WI/Wind 全 A 基准 | 已构建 Wind 全指数收盘 matrix，factor.py 按 `881001.WI` 切列后执行旧版风险调整动量公式。 | 已裁决 A：使用 Wind 881001.WI；不得用中证全指 B 方案替代。 |
| UMR_6M | UMR_6M | 已完成：保持 881001.WI/Wind 全 A 基准 | 已构建 Wind 全指数收盘 matrix，factor.py 按 `881001.WI` 切列后执行旧版风险调整动量公式。 | 已裁决 A：使用 Wind 881001.WI；不得用中证全指 B 方案替代。 |
| VICM | VICM | 已裁决 A：旧申万/Wind 行业收益 | 旧版依赖行业归属与行业收益。 | 已裁决 A：补齐旧申万/Wind 行业收益源后施工；不得用本地 B 方案替代。 |
| VICR | VICR | 已裁决 A：旧申万/Wind 行业收益 | 旧版依赖行业归属与行业收益。 | 已裁决 A：补齐旧申万/Wind 行业收益源后施工；不得用本地 B 方案替代。 |

### S1 旧代码语义冲突（3，已裁决 S 审计方案；已转可计算）

| 因子 | 旧代码实际实现 | 语义冲突点 | 已裁决方案 |
|---|---|---|---|
| CASH_EQUI | `self.get_finindic('i_ADVOOPER_PCT', factor)` 后 `financial_indicator_process` | 因子名/描述是类现金资产占比，但旧代码实际复用 `ADVOOPER_PCT` 口径。 | 已裁决 S：以旧代码 `i_ADVOOPER_PCT` 为事实源；已用 RQ `advance_from_customers`、`contract_liabilities`、`operating_revenueTTM` matrix 转为可计算。 |
| SUR | `self.get_finindic('i_OPER_REV_Q', 'i_NI_Q')` 后实际全程使用 `i_NI_Q`、`i_NI_Q_YOY` 计算 surprise | 因子名/描述是营收 surprise，但旧代码实际计算净利润 surprise。 | 已裁决 S：保留旧代码净利润序列口径；已用 RQ `adjusted_net_profit` PIT 季度序列转为可计算。 |
| CFP_LOG_OLS_RESID | `get_valuataion(dt, ['NET_INCR_CASH_CASH_EQU_TTM', 'S_VAL_MV'])` 后 `get_ratio_factor(...).resid` | 中文描述写自由现金流对市值回归残差，但旧代码使用现金及现金等价物净增加额 TTM 对市值回归。 | 已裁决 S：使用旧代码 `NET_INCR_CASH_CASH_EQU_TTM / S_VAL_MV` log OLS residual；已用 Wind `cn_eq_stock_valinfo` matrix 转为可计算，不得用自由现金流字段替代。 |

S1 短区间 smoke（2026-05-25 至 2026-05-29，全 A，六口径输出）：

- `CASH_EQUI`: `score_n_raw` 非空 22,950，日均 4,590；`score` 非空 22,945，日均 4,589。
- `SUR`: `score_n_raw` 非空 22,985，日均 4,597；`score` 非空 22,980，日均 4,596。
- `CFP_LOG_OLS_RESID`: `score_n_raw` 非空 25,275，日均 5,055；`score` 非空 25,265，日均 5,053。

## 数据施工优先级建议

1. 第一批：`M1` 中 RQ raw fin / RQ factor 能覆盖的 OP、NP、NPM、现金流、估值、增长稳定性、EPS、股东户数。
2. 第二批：`M1` 中 GoGoal FY2/NP_ADJUST/UEPERC、Gild 基金持仓消费侧因子施工。
3. 第三批：`M1` 新增的 RQ 涨跌停矩阵已完成；`D1` 的 ROIC 历史 backfill + matrix 已完成；QFII Gild raw→matrix→factor 已完成。
4. 第四批：`D2` 中 AOG、UMR、Wind rolling consensus 已按 A 方案完成；剩余严格申万 801 行业收益/成分仍需 raw 级补齐。
5. S1 三项：已裁决按 S 审计方案处理，底层 matrix 已补齐并转为可计算；后续按旧版输出锚点验收，不再作为 raw 级不可计算阻塞。
