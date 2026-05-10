# GoGoal (朝阳永续) 数据字典概览

## 数据库信息

| 属性 | 值 |
|------|---|
| 数据库 | Oracle RAC (3节点) |
| Hosts | 10.70.13.27, 10.70.13.28, 10.70.13.29 |
| Port | 1521 |
| Service | hqdb_cs |
| Schema | GOGOAL2 |
| 表数量 | 141 |

## 数据分类

### 基础库 > 基础数据 (16表)

| 中文名 | DB表名 | 类型 |
|--------|--------|------|
| 业绩预告表 | `fin_performance_forecast` | 时序 |
| 业绩快报表 | `fin_performance_express` | 时序 |
| 股票基础信息表 | `bas_stk_information` | 快照 |
| 指数成分股表 | `qt_idx_constituents` | 时序 |
| 行业分类标准表 | `qt_indus_categories` | 快照 |
| 公司股本结构表 | `bas_comp_capstructure` | 时序 |
| 行业成分股表 | `qt_indus_constituents` | 时序 |
| 股票分配历史表 | `bas_stk_hisdistribution` | 时序 |
| 股票历史行情(日频) | `qt_stk_daily` | 时序 |
| 交易日期表 | `qt_trade_date` | 快照 |
| 业绩风险标签 | `fin_stk_risk_perf` | 时序 |
| 经营风险标签 | `fin_stk_risk_mgmt` | 时序 |
| 公告风险标签 | `fin_stk_risk_ann` | 时序 |
| 违约风险标签 | `fin_stk_risk_dflt` | 时序 |
| 退市风险标签 | `fin_stk_risk_delisting` | 时序 |
| 主要财务数据表 | `fin_main_indicators` | 时序 |

### 基础库 > 卖方预测 (15表)

| 中文名 | DB表名 |
|--------|--------|
| 卖方预测数据表 | `rpt_forecast_stk` |
| 报告评级调整表 | `rpt_rating_adjust` |
| 报告目标价调整表 | `rpt_target_price_adjust` |
| 报告盈利预测调整表 | `rpt_earnings_adjust` |
| 研报与研究员对应表 | `rpt_report_author` |
| 研究员信息表 | `rpt_author_information` |
| 机构信息表 | `rpt_organ_information` |
| 卖方评级对照表 | `rpt_rating_compare` |
| Go-Goal评级表 | `rpt_gogoal_rating` |
| 报告分类表 | `rpt_report_type` |
| 报告股本表 | `rpt_report_capital` |
| 报告事件提示表 | `rpt_report_event` |
| 非个股报告数据可信度 | `rpt_report_reliability` |
| 新财富研究员表 | `der_new_fortune_author` |
| 水晶球奖研究员表 | `der_crystalball_author` |

### 基础库 > 一致预期 (14表)

| 中文名 | DB表名 |
|--------|--------|
| 个股一致预期数据表 | `con_forecast_stk` |
| 个股一致预期评级表 | `con_rating_stk` |
| 个股一致预期目标价表 | `con_target_price_stk` |
| 指数一致预期数据表 | `con_forecast_idx` |
| 申万行业一致预期 | `con_forecast_sw` |
| GICS行业一致预期 | `con_forecast_gics` |
| 中金行业一致预期 | `con_forecast_cicc` |
| 中信行业一致预期 | `con_forecast_citic` |
| 个股一致预期(滚动) | `con_forecast_roll_stk` |
| 指数一致预期(滚动) | `con_forecast_roll_idx` |
| 申万行业一致预期(滚动) | `con_forecast_roll_sw` |
| GICS行业一致预期(滚动) | `con_forecast_roll_gics` |
| 中金行业一致预期(滚动) | `con_forecast_roll_cicc` |
| 中信行业一致预期(滚动) | `con_forecast_roll_citic` |

### 因子库 (6表)

| 中文名 | DB表名 |
|--------|--------|
| 盈利因子 | `t_factor_profit_stk` |
| 成长因子 | `t_factor_growth_stk` |
| 估值因子 | `t_factor_value_stk` |
| 情绪因子 | `t_factor_emotion_stk` |
| 规模因子 | `t_factor_scale_stk` |
| 确定性因子 | `T_Api_Stock_Score` |

## 公共字段 (所有表共有, 导出时丢弃)

| 字段 | 类型 | 说明 |
|------|------|------|
| `id` | bigint | 自增流水号 |
| `entrytime` | datetime | 入库时间 |
| `updatetime` | datetime | 最后更新时间 |
| `tmstamp` | bigint | 增量下载标识 (自增, 增量查询用) |

## 表名前缀约定

| 前缀 | 含义 |
|------|------|
| `bas_` | 基础信息 (Basic) |
| `qt_` | 行情/市场 (Quote) |
| `fin_` | 财务数据 (Financial) |
| `rpt_` | 研报/预测 (Report) |
| `con_` | 一致预期 (Consensus) |
| `der_` | 衍生数据 (Derived) |
| `pt_` | 专利数据 (Patent) |
| `gs_` | 金股数据 (Golden Stock) |
| `t_factor_` | 因子库 (Factor) |

## 数据字典 API

- 文档地址: https://gogoaldata.go-goal.cn/html/Index.html?code=135
- 探索工具: `skills/gogoal/scripts/browse_gogoal.py`
