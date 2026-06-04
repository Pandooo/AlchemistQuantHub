---
matrix_schema:
  ann_date_col: tradingday
  biz_date_col: tradingday
  symbol_col: secucode
  form: OTV
  field_roles:
    ann_date: tradingday
    biz_date: tradingday
    symbol: secucode
---

# 聚源 JYDB 数据源

> 导航: [[MOC|← 数据总览]] · [[raw/gild/FIELD_INDEX|字段索引]]

聚源数据库 (JYDB) 为 Oracle 落地库。当前项目将 GILD 定位为**指数成分 / 权重历史主源**；A 股行情、估值、财务、财务因子与行业分类的新研究默认改走 [[raw/ricequant/README|RiceQuant]]。GILD 其他已落地数据仅作为存量文件事实存在，不作为新研究选源或财务数据参考入口。

## 数据获取方式

半自动搬运流水线 — 远程导出 → 邮件传输 → 本地导入:

```
远程 Oracle (聚源授权内网)              本地处理
┌───────────────────────────────┐     ┌───────────────────────────────┐
│ gild_export.py --only <keys>  │     │ gild_import.py <收件目录>      │
│  (主板 + 科创板自动合并)        │ ──→ │  → .data/raw/gild/ 归档        │
│  → gild_packages/*.bin        │     │                               │
│    (≤48MB 邮件分片)            │     │ gild_merge_incr.py (增量合并)  │
└───────────────────────────────┘     │ 指数成分 / 权重增量合并        │
                                      └───────────────────────────────┘
```

- **脚本**: `agent/skills/data/gild/scripts/gild_export.py` (远程) / `gild_import.py` + `gild_merge_incr.py` (本地)
- **Skill 入口**: `/auto-data:gild`

## 数据清单

共 **80+ 数据集**。各数据集字段定义见 [[raw/gild/FIELD_INDEX|FIELD_INDEX]]，子目录 README 描述覆盖范围与注意事项。

### A 股 — 行情 / 估值 / 基础

- [[raw/gild/cn_eq_stock_basicinfo/README|cn_eq_stock_basicinfo]] — 基本信息 (51 列, 快照)
- [[raw/gild/cn_eq_stock_quote_1d/README|cn_eq_stock_quote_1d]] — 日行情 OHLCV + 复权因子 (13 列, 年度分区)
- [[raw/gild/cn_eq_stock_valuation_1d/README|cn_eq_stock_valuation_1d]] — 每日估值 PE/PB/PS/PCF (27 列)
- [[raw/gild/cn_eq_stock_price_limit/README|cn_eq_stock_price_limit]] — 日涨跌停价 (6 列)
- [[raw/gild/cn_eq_stock_adj_factor/README|cn_eq_stock_adj_factor]] — 复权因子快照
- [[raw/gild/cn_eq_stock_dividinfo/README|cn_eq_stock_dividinfo]] — 分红送转事件 (50 列)
- [[raw/gild/cn_eq_stock_st/README|cn_eq_stock_st]] — ST/退市历史
- [[raw/gild/cn_eq_stock_suspension/README|cn_eq_stock_suspension]] — 停牌复牌历史
- [[raw/gild/cn_eq_stock_industry/README|cn_eq_stock_industry]] — 行业分类历史 (中信/申万/证监会/GICS)
- [[raw/gild/cn_eq_stock_sharestru/README|cn_eq_stock_sharestru]] — 股本结构变动 (44 列)
- [[raw/gild/cn_eq_stock_freefloat/README|cn_eq_stock_freefloat]] — 自由流通股本 (20 列)
- [[raw/gild/cn_eq_stock_top10holders/README|cn_eq_stock_top10holders]] — 前十大股东 (28 列, 年度分区)
- [[raw/gild/cn_eq_stock_suppcust/README|cn_eq_stock_suppcust]] — 前五大供应商与客户 (10 列)

### A 股 — 财务

- [[raw/gild/cn_eq_stock_fininfo/README|cn_eq_stock_fininfo]] — **PIT 量化版** 三大表 + 单季/TTM + 衍生 + 附注 (494 文件, 6.4M 行；存量目录, 不作为新研究选源)
- [[raw/gild/cn_eq_stock_fininfo_wind/README|cn_eq_stock_fininfo_wind]] — **Wind schema 视图** (存量目录, 不作为新研究选源)
- [[raw/gild/cn_eq_stock_express/README|cn_eq_stock_express]] — 业绩快报 (103 列)
- [[raw/gild/cn_eq_stock_forecast/README|cn_eq_stock_forecast]] — 业绩预告 (24 列)

### A 股 — 一致预期 / 盈利预测

- [[raw/gild/cn_eq_stock_consensus/README|cn_eq_stock_consensus]] — 一致预期 (117 列)
- [[raw/gild/cn_eq_stock_profit_forecast/README|cn_eq_stock_profit_forecast]] — 分析师个股盈利预测明细 (48 列)
- [[raw/gild/cn_eq_stock_analyst_rating/README|cn_eq_stock_analyst_rating]] — 分析师评级统计 90d 滚动 (25 列)
- [[raw/gild/cn_eq_stock_analyst_target_price/README|cn_eq_stock_analyst_target_price]] — 目标价统计 90d 滚动 (21 列)

### A 股 — 股东结构

- [[raw/gild/cn_eq_stock_top10holders/README|cn_eq_stock_top10holders]] — 前十大股东 (28 列)
- [[raw/gild/cn_eq_stock_sharestru/README|cn_eq_stock_sharestru]] — 股本结构变动 (44 列)
- [[raw/gild/cn_eq_stock_freefloat/README|cn_eq_stock_freefloat]] — 自由流通股本 (20 列)
- [[raw/gild/cn_eq_stock_holdnum/README|cn_eq_stock_holdnum]] — 股东户数季频 (29 列)
- [[raw/gild/cn_eq_stock_holding_stat/README|cn_eq_stock_holding_stat]] — 股东持股统计全表 (LC_StockHoldingSt, 146 列, 含 QFII/基金/保险/社保等机构字段)

### A 股 — 市场微观结构 / 资金流

- [[raw/gild/cn_eq_stock_capflow_1d/README|cn_eq_stock_capflow_1d]] — 个股资金流向 (20 列)
- [[raw/gild/cn_eq_stock_blocktrade_1d/README|cn_eq_stock_blocktrade_1d]] — 大宗交易成交明细 (18 列)
- [[raw/gild/cn_eq_stock_toplist_1d/README|cn_eq_stock_toplist_1d]] — 龙虎榜 (34 列)
- [[raw/gild/cn_eq_stock_margin_stat_1d/README|cn_eq_stock_margin_stat_1d]] — 融资融券全市场日度汇总 (10 列)

### A 股 — 管理层 / 公司治理

- [[raw/gild/cn_eq_stock_exec_holdings/README|cn_eq_stock_exec_holdings]] — 管理层持股及报酬 (26 列)
- [[raw/gild/cn_eq_stock_reward_stat/README|cn_eq_stock_reward_stat]] — 管理层报酬统计 (11 列)
- [[raw/gild/cn_eq_stock_leader_position/README|cn_eq_stock_leader_position]] — 领导人任职情况 (18 列)

### A 股 — 股指期货 / 期权

- [[raw/gild/cn_eq_fut_quote_1d/README|cn_eq_fut_quote_1d]] — 股指期货日行情 IF/IH/IC/IM (27 列)
- [[raw/gild/cn_eq_fut_member_rank/README|cn_eq_fut_member_rank]] — 股指期货席位持仓排名 (11 列)
- [[raw/gild/cn_eq_opt_quote_1d/README|cn_eq_opt_quote_1d]] — ETF/股指期权日行情 (33 列)
- [[raw/gild/cn_eq_opt_greeks_1d/README|cn_eq_opt_greeks_1d]] — 期权每日希腊字母

### 指数

- [[raw/gild/cn_eq_index_basicinfo/README|cn_eq_index_basicinfo]] — 指数基本信息 (36 列)
- [[raw/gild/cn_eq_index_members/README|cn_eq_index_members]] — 指数成分进出记录
- [[raw/gild/cn_eq_index_weight/README|cn_eq_index_weight]] — 指数成分权重
- [[raw/gild/cn_eq_index_quote/README|cn_eq_index_quote]] — 指数日行情 (12 列)
- [[raw/gild/cn_eq_index_valuation/README|cn_eq_index_valuation]] — 指数估值 PE/PB/股息率/PEG (34 列)
- [[raw/gild/cn_eq_index_capflow_1d/README|cn_eq_index_capflow_1d]] — 指数资金流向 (22 列)

### 基金

- [[raw/gild/cn_fund_basicinfo/README|cn_fund_basicinfo]] — 基本信息 (81 列)
- [[raw/gild/cn_fund_nav/README|cn_fund_nav]] — 净值 + 复权因子 (日频)
- [[raw/gild/cn_fund_share/README|cn_fund_share]] — 份额变动
- [[raw/gild/cn_fund_manager/README|cn_fund_manager]] — 基金经理变更
- [[raw/gild/cn_fund_dividend/README|cn_fund_dividend]] — 基金分红
- [[raw/gild/cn_fund_asset_allocation/README|cn_fund_asset_allocation]] — 资产配置
- [[raw/gild/cn_fund_portfolio/README|cn_fund_portfolio]] — 重仓股 (前 10)
- [[raw/gild/cn_fund_portfolio_detail/README|cn_fund_portfolio_detail]] — 持仓明细 (全披露, ~20M 行)
- [[raw/gild/cn_fund_bond_portfolio_detail/README|cn_fund_bond_portfolio_detail]] — 债券持仓明细
- [[raw/gild/cn_fund_future_portfolio_detail/README|cn_fund_future_portfolio_detail]] — 期货持仓明细

### 商品期货

- [[raw/gild/cn_cm_fut_variety/README|cn_cm_fut_variety]] — 品种规格
- [[raw/gild/cn_cm_fut_contract/README|cn_cm_fut_contract]] — 合约基本信息
- [[raw/gild/cn_cm_fut_quote_1d/README|cn_cm_fut_quote_1d]] — 合约日行情 (20 列)
- [[raw/gild/cn_cm_opt_iv/README|cn_cm_opt_iv]] — 商品期权隐含波动率

### 期货仓单

- [[raw/gild/cn_fut_wr_stat/README|cn_fut_wr_stat]] — 仓单统计 (78 品种)

### 固收 / 债券

- [[raw/gild/cn_fi_index_basicinfo/README|cn_fi_index_basicinfo]] — 债券指数基本信息
- [[raw/gild/cn_fi_index_quote/README|cn_fi_index_quote]] — 债券指数日行情
- [[raw/gild/cn_fi_ccdc_index/README|cn_fi_ccdc_index]] — 中债指数 CBA 全系列 (16 列)
- [[raw/gild/cn_fi_rate/README|cn_fi_rate]] — 中债登国债 + 政金债收益率曲线 (7 列)
- [[raw/gild/cn_bond_convert/README|cn_bond_convert]] — 可转债基本信息
- [[raw/gild/cn_bond_quote_1d/README|cn_bond_quote_1d]] — 交易所债券日度行情 (**待搬运**)
- [[raw/gild/cn_bond_convert_quote_1d/README|cn_bond_convert_quote_1d]] — 可转债日度行情 (**待搬运**)
- [[raw/gild/cn_bond_ib_deriv_1d/README|cn_bond_ib_deriv_1d]] — 银行间债券衍生行情 (**待搬运**)

### 港股

- [[raw/gild/hk_eq_stock_basicinfo/README|hk_eq_stock_basicinfo]] — 证券基础信息
- [[raw/gild/hk_eq_stock_adj_factor/README|hk_eq_stock_adj_factor]] — 复权因子
- [[raw/gild/hk_eq_stock_quote_1d/README|hk_eq_stock_quote_1d]] — 日行情 (12 列)
- [[raw/gild/hk_eq_stock_valuation_1d/README|hk_eq_stock_valuation_1d]] — 日估值 (19 列)
- [[raw/gild/hk_eq_stock_fininfo/README|hk_eq_stock_fininfo]] — 财务 bs/is/cf + fin_index (4 子表)
- [[raw/gild/hk_eq_stock_industry/README|hk_eq_stock_industry]] — 行业分类 (恒生)
- [[raw/gild/hk_eq_index_basicinfo/README|hk_eq_index_basicinfo]] — 港股指数基本信息
- [[raw/gild/hk_eq_index_members/README|hk_eq_index_members]] — 港股指数成分进出
- [[raw/gild/hk_eq_index_quote_1d/README|hk_eq_index_quote_1d]] — 港股指数日行情

### 美股

- [[raw/gild/us_eq_stock_basicinfo/README|us_eq_stock_basicinfo]] — 美股基础信息 (16 列)
- [[raw/gild/us_eq_stock_quote_1d/README|us_eq_stock_quote_1d]] — 美股日行情 (12 列, 1960~2018)

### 宏观

- [[raw/gild/cn_macro_indicators/README|cn_macro_indicators]] — 指标元数据 + 分类树
- [[raw/gild/cn_macro_data/README|cn_macro_data]] — 指标数据 (按 L1 根分类)
- [[raw/gild/cn_macro_gdp/README|cn_macro_gdp]] — GDP 数据 (1952~)
- [[raw/gild/cn_macro_price/README|cn_macro_price]] — 价格指标 (CPI/PPI)
- [[raw/gild/cn_macro_key_series/README|cn_macro_key_series]] — 关键序列

## 重要提示

### 科创板分表

聚源对 A 股主库 (product 103) 与科创板 (product 489) 做物理分表。`gild_export.py` 已在导出时自动合并主板 + STIB 表，本地 parquet 包含科创板数据。详细的 STIB 表对应关系与 agent 硬约束见 `agent/skills/data/gild/SKILL.md`。

### 财务数据选源

A 股策略 / 因子代码的财务数据默认使用 [[raw/ricequant/README|RiceQuant]] 已落地 raw 与对应 matrix；GILD 财务目录不作为新研究选源或财务数据参考。若发现 RiceQuant 缺字段，应先检查 `cn_cs_factor_financial_1d` 是否未落地或未转 matrix，再进入补字段 / 补 matrix 流程；不得直接把 GILD 财务重新设为候选源。

## 约定

- **编码**: `secu_code` (如 `600519`)，导出时已 JOIN SecuMain 完成转换
- **日期**: date 类型
- **字段名**: snake_case (由 CamelCase 转换)
- **金额单位**: 人民币元 (无特殊说明)

## 在多源矩阵中的定位

GILD 在当前多源矩阵中只承担指数成分 / 权重历史主源；其他品类按 RiceQuant 优先、专项源补充的规则选源:

| 数据源 | 定位 | 覆盖 |
|--------|------|------|
| **ricequant** (米筐) | A 股主源 | 行情、估值、财务、财务因子、行业、交易日历等 |
| **gild** (聚源) | 指数成分 / 权重主源 | 指数成分进出、指数权重 |
| wind | 参考 / 专项 | Wind 字段映射、万得全 A、部分一致预期分歧度 |
| ifind | 兜底 / 专项 | EDB 宏观 (49 万+ 指标) 与其他缺口数据 |
| mysteel | 补充 | 大宗商品现货/基差/库存/利润 |
| tushare | 存量 | 仅存量 1min 高频数据 (日频责任已让出) |
