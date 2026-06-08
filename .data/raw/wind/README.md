---
matrix_schema:
  form: INDEX
  raw_structure: source_index
  matrix_conversion: not_direct_dataset
  conversion_note: 源级/总览 README 仅用于导航和字段索引；ann/biz 角色以 leaf raw dataset README 为准。
---

# Wind 金融终端数据源

> 导航: [[MOC|← 数据总览]] · [[raw/wind/FIELD_INDEX|字段索引]]

Wind 金融终端 Oracle 11.x 落地库 — **在多源矩阵中作为参考 / 专项数据源**，承担 Wind 独有字段补充 (尤其卖方一致预测分歧度、Wind 行业/自编指数) 和跨源字段映射对齐基准。A 股财务的新研究默认使用 [[raw/ricequant/README|RiceQuant]]。

## 选源定位 (⭐ 核心)

项目 A 股主线数据源优先级: **RiceQuant 主 → GILD 指数成分/权重 → Wind 专项参考 → iFinD 兜底**。

| 维度 | RiceQuant | wind | 场景判断 |
|------|------|------|---------|
| 数据覆盖 | A 股行情/估值/财务/行业主源 | 专项表 + 全量指数补充 | 大部分 A 股日频/财务需求优先 RiceQuant；Wind 用于指数补充/字段口径 |
| PIT 留痕 | 以 RQ API 与 matrix 元数据为准 | ❌ 修正报告合入历史 | 策略复现/回测禁用 Wind 财务 |
| 字段命名 | RQ 标准字段 | wind 通用标准 | 字段映射基准可用 wind |
| 卖方一致预测 | 不作为当前主源 | ✅ 91 列 + 上下调分歧度 | 需要分歧度/改判统计优先 wind |
| Wind 行业/自编指数 | 覆盖有限 | 全量行情/成分 + 881001 legacy 包 | Wind 自编指数取数用 wind |
| 更新频率 | 人工月度搬运 | 人工按需搬运 | 两者都需手工, 评估时按数据鲜度 |

### 什么时候应该用 wind?

1. **卖方一致预期分歧度 / 改判统计** — `cn_eq_stock_consensus`
   - 场景: 需要 EBIT/EBITDA/ROA/ROE 等 13 组一致预期、每组 5 个统计量 + `upgrade/downgrade/maintain` 分歧度字段
   - 区别: wind 独有上下调计数更适合情绪/改判研究；主线一致预期优先检查 [[raw/gogoal/README|GoGoal]]
2. **Wind 指数补充** — `cn_eq_index_mktinfo_1d` / `cn_eq_index_valinfo` / `cn_eq_index_members` / `cn_eq_index_wind_industries_mktinfo_1d` / `cn_eq_index_wind_members`
   - 场景: 需要 Wind 普通指数、Wind 行业/自编指数的全量行情、估值或历史成分
   - 旧 `cn_eq_index_wanda` 仅保留 881001.WI 专用兼容包；新搬运入口使用 `wind_export.py --only index_all`
3. **Wind 独有衍生字段 (FCFF/FCFE/EBIT/EBITDA)** — `cn_eq_stock_finderiv`
   - 场景: 研报特意用 wind 自定义算法；用于算法差异研究，不作为默认财务源
4. **字段映射对齐验证** — `cn_eq_stock_fininfo` (BS/IS/CF)
   - 场景: 做跨源字段映射和历史一致性验证

### 什么时候禁止用 wind?

1. **日常策略复现的财务数据** — wind 清洗逻辑将修正财报合入历史版本 (丢失 PIT 留痕)
   → 统一用 RiceQuant 财务 / 财务因子 matrix
2. **A 股个股日频行情/估值/基金** — RiceQuant 已作为主源, 默认无需二次 wind；普通指数成分 / 权重仍优先检查 GILD/RiceQuant, Wind 指数包作为补充和交叉验证。研报严格复现明确需要 Wind 供应商口径时, 必须先转 matrix 并在 SPEC/ALIGN 中标注用途。
3. **个股分钟级数据** — 两者都不覆盖, 用 `.cache/tushare/cn_eq_stock_mktinfo_1min` 存量

## 接入方式

- **类型**: Oracle 11.x 落地库，人工搬运模式
- **流程**: 一键导出脚本 (`scripts/wind_export.py` / `scripts/wind_consensus_export.py`) → 邮件传输 (≤48MB 分片) → 本地导入 (`skills/wind/scripts/wind_import.py`)
- **Skill**: `/auto-data:wind`

## 数据集清单 (核心维护表, 含 TEAM Wind 补充)

| 数据集 | 说明 | Wind 表 | 分区 | 状态 |
|--------|------|---------|------|------|
| [[raw/wind/cn_eq_stock_consensus/README|cn_eq_stock_consensus]] | A 股卖方一致预测 (91 列, 1,137 万行, 含 upgrade/downgrade/maintain 分歧度) | AShareConsensusData | 年度 | ✅ 已到位 |
| [[raw/wind/cn_eq_stock_consensus_rolling/README|cn_eq_stock_consensus_rolling]] | A 股滚动一致预测全表, 含 `YOY` / `YOY2` 旧版基础因子口径字段 | AShareConsensusRollingData | 年度 | ✅ 已导入 (1990~2027, 3,844 万行; legacy Wind forecast 因子源) |
| [[raw/wind/cn_eq_stock_finderiv/README|cn_eq_stock_finderiv]] | A 股财务衍生指标 (125 列, FCFF/FCFE/EBIT/EBITDA/ROE/YoY) | AShareFinancialderivative | 年度 (1990~2026) | ✅ 已到位 (29 万行, ⚠️ 无 PIT) |
| [[raw/wind/cn_eq_stock_fininfo/README|cn_eq_stock_fininfo]] | A 股原始财务报表 (BS 188/IS 110/CF 120) | AShareBalanceSheet / AShareIncome / AShareCashFlow | 年度 × 报表 | ✅ 已到位 (⚠️ 仅限映射对齐验证, 禁入策略) |
| [[raw/wind/cn_eq_stock_valinfo/README|cn_eq_stock_valinfo]] | A 股估值衍生指标, 含 Wind 总市值 `s_dq_mv` | AShareEODDerivativeIndicator | 年度 | ✅ 已导入 (1990~2026 有效, 2,750 万行; TEAM 对齐源) |
| [[raw/wind/cn_fund_basicinfo/README|cn_fund_basicinfo]] | 公募基金基本信息, 含基金类型、风格、初始份额、指数基金标记 | ChinaMutualFundDescription | 单文件 | ✅ 已导入 (31,740 行; TEAM 基金池对齐源) |
| [[raw/wind/cn_fund_stock_portfolio/README|cn_fund_stock_portfolio]] | 公募基金股票持仓, 含公告日、报告期、持股市值/数量/NAV 比例 | ChinaMutualFundStockPortfolio | 年度 | ✅ 已导入 (1998~2026, 1,802 万行; TEAM 持仓对齐源) |
| [[raw/wind/cn_eq_index_basicinfo/README|cn_eq_index_basicinfo]] | 指数基本信息 | AIndexDescription | 单文件 | ✅ 已导入 (70,237 行) |
| [[raw/wind/cn_eq_index_mktinfo_1d/README|cn_eq_index_mktinfo_1d]] | 普通指数全量日行情 | AIndexEODPrices | 年度 | ✅ 已导入 (1990~2026, 23,997,126 行) |
| [[raw/wind/cn_eq_index_valinfo/README|cn_eq_index_valinfo]] | 指数全量估值 | AIndexValuation | 年度 | ✅ 已导入 (1990~2026, 29,722,942 行) |
| [[raw/wind/cn_eq_index_members/README|cn_eq_index_members]] | 普通指数全量成分历史 | AIndexMembers | 单文件 | ✅ 已导入 (962,602 行) |
| [[raw/wind/cn_eq_index_wind_industries_mktinfo_1d/README|cn_eq_index_wind_industries_mktinfo_1d]] | Wind 行业/自编指数全量日行情 + `mv_total` 补充字段 | AIndexWindIndustriesEOD ⟕ AIndexValuation | 年度 | ✅ 已导入 (1990~2026, 21,343,502 行; `mv_total` 对部分指数为空) |
| [[raw/wind/cn_eq_index_wind_members/README|cn_eq_index_wind_members]] | Wind 自编指数全量成分历史 | AIndexMembersWIND | 单文件 | ✅ 已导入 (2,980,491 行) |
| [[raw/wind/cn_eq_index_wanda/README|cn_eq_index_wanda]] | LEGACY: 万得全 A 881001.WI 行情+总市值 (12 列) | AIndexWindIndustriesEOD ⟕ AIndexValuation | 年度 | ✅ 已到位 (1990~2026, 8,619 行); 新维护入口使用 `index_all` |
| [[raw/wind/hk_eq_stock_basicinfo/README|hk_eq_stock_basicinfo]] | **港股**基本信息 (27 列, 含 compcode JOIN 键/港股通/H 股标记/上市板) | HKShareDescription | 单文件 | ✅ 已到位 (511,953 行, 含历史并行代码) |
| [[raw/wind/hk_eq_stock_fininfo/README|hk_eq_stock_fininfo]] | **港股**三大报表 GSD (BS 74/IS 68/CF 33 列, 含 object_id) — 主键 s_info_compcode, 需 JOIN basicinfo 取 wind_code | HKGSDBalanceSheet / HKGSDIncome / HKGSDCashFlow | 年度 × 报表 | ✅ 已到位 (BS 34文件 / IS 35文件 / CF 32文件; 含 object_id 物理主键区分源端多版本) |
| [[raw/wind/cn_eq_strange_trade_1d/README|cn_eq_strange_trade_1d]] | A 股异动股票上榜 (11 列, 2M 行, 区间型事件: `s_strange_bgdate`~`s_strange_enddate`) | ASHARESTRANGETRADE | 年度 (按 s_strange_enddate 分区) | 🔄 raw 已导入 (待 structurer 分区归档, 见 `cn_eq_strange_trade_1d_raw/all.parquet`) |

> 全量指数包统一使用 `agent/skills/data/wind/scripts/wind_export.py --only index_all` 搬运。导入后运行 `validate_import.py` 并重建字段索引。
> `cn_eq_strange_trade_1d` 作为异常交易事件的独立交叉校验源，pipeline 已就位，`s_variant_type` 枚举待整理。

### ⚠️ wind 港股数据使用约束

1. **需 JOIN basicinfo 取 wind_code**: HKGSD 三表主键是 `s_info_compcode`（10 字符加密 ID），无 WindCode。使用时先 JOIN `hk_eq_stock_basicinfo` 的 `(s_info_compcode, wind_code)` 映射。
2. **Wind 端无港股财务指标/衍生指标表**: 无对应 A 股的 AShareFinancialIndicator / AShareFinancialderivative。港股衍生指标 (ROE/EPS/PE) 当前不设默认财务入口；如需研究需先走数据可用性盘点与 matrix 接入。
3. **多版本处理** (2026-04-21 起): BS/IS/CF 三表含物理主键 `object_id`。完整主键 `(业务键 + object_id)` 0 重复, 但业务键本身仍有 0.005%~0.44% 多版本 (原始/重述/精度差异)。下游策略用按 `ann_dt` DESC 取最新:

```python
bs = (pd.read_parquet('.cache/wind/hk_eq_stock_fininfo/bs/MRQ/2024.parquet')
      .sort_values('ann_dt')
      .drop_duplicates(
          subset=['s_info_compcode', 'report_period', 'report_type', 'statement_type'],
          keep='last'))
```

### ⚠️ wind 财务数据使用约束

`cn_eq_stock_fininfo` 和 `cn_eq_stock_finderiv` **仅用于跨源字段映射的对齐验证基准**，
**禁止在策略复现/因子构建中直接使用**。原因: wind 清洗逻辑将"修正财报"直接合入历史版本，失去 PIT 留痕；
策略统一使用 RiceQuant 财务 / 财务因子 matrix；若需要 Wind 字段名口径，先补 RiceQuant 字段映射，不把 Wind 财务直接接入策略。

### WHF legacy 财务处理链

旧 WHF 基础因子不是直接读取 Wind 源表, 而是先用 dumper 每个交易日重放成 `Q0/Q1/...` 日切快照:

- 正式财报: `AShareIncome` / `AShareBalanceSheet` / `AShareCashFlow` 同时导出普通口径 `STATEMENT_TYPE in (408001000, 408005000)` 和调整口径 `STATEMENT_TYPE in (408004000, 408050000)`。
- 因子读取时先取 `Adjusted` 值, 再按报告期、缺失值、`ACTUAL_ANN_DT` 和同日 `STATEMENT_TYPE` 优先级回退到普通口径。
- 快报: `AShareProfitExpress` 与 `AShareIncome` 拼接, 形成 `AShareExpressNP/OR/OP` 日切源。
- 预告: `AShareProfitNotice`、`AShareProfitExpress`、`AShareIncome` 拼接, 形成 `AShareNoticeNPMin` / `AShareNoticeNPMinAdjusted` 日切源。

这套日切处理能解释部分 legacy smoke 差异, 但不代表 Wind 应成为 AQH 基础财务源。抽样对比显示, 在 2015-06-26 和 2020-06-26 截面, 同一报告期下 Wind `tot_oper_rev/oper_rev/net_profit_excl_min_int_inc/net_profit_after_ded_nr_lp` 与 RQ `revenue/operating_revenue/net_profit_parent_company/net_profit_deduct_non_recurring_pnl` 基本一致；差异主要来自报告期选择、公告版本、普通/调整口径选择和快报/预告混合链。正式可回测财务仍优先 [[raw/ricequant/cn_cs_fin/README|RQ cn_cs_fin ALL]]。

当前本地 Wind raw 覆盖还有历史缺口: [[raw/wind/cn_eq_stock_profitexpress/README|cn_eq_stock_profitexpress]] / [[raw/wind/cn_eq_stock_profitnotice/README|cn_eq_stock_profitnotice]] 仅 2025-2026, [[raw/wind/cn_eq_stock_mktinfo_1d/README|cn_eq_stock_mktinfo_1d]] 仅 2026, [[raw/wind/cn_eq_stock_finind/README|cn_eq_stock_finind]] 仅 2022-2026。2015/2018/2020 的 F2 smoke 不应在这些历史缺口上强行使用 Wind 近似。

## 典型使用案例

```python
import pandas as pd

# ✅ 场景 1: 卖方一致预期分歧度研究 (用 wind)
cons = pd.read_parquet(".cache/wind/cn_eq_stock_consensus/2024.parquet")
cons["eps_dispersion"] = (cons["eps_max"] - cons["eps_min"]) / cons["eps_avg"].abs()
# 上调/下调/维持分歧度
# main_bus_inc_upgrade / main_bus_inc_downgrade / main_bus_inc_maintain

# ✅ 场景 2: Wind 自编指数行情/总市值补充 (用 wind)
wind_index = pd.read_parquet(".data/raw/wind/cn_eq_index_wind_industries_mktinfo_1d/2024.parquet")
# 覆盖 AIndexWindIndustriesEOD 全量指数；旧 cn_eq_index_wanda 仅保留 881001.WI 兼容包

# ✅ 场景 3: Wind 特定算法 FCFF / FCFE 研究 (用 wind)
finderiv = pd.read_parquet(".cache/wind/cn_eq_stock_finderiv/2024.parquet")
fcff = finderiv[finderiv["statement_type"] == "合并报表"][["s_info_compcode", "enddate", "fcff", "fcfe"]]
# 需 JOIN AShareDescription 转 compcode → wind_code

# ❌ 反例 1: 日常 PE 因子 (不要用 wind)
# 错: 走 wind                  对: RiceQuant 估值 matrix

# ❌ 反例 2: 策略的 ROE 计算 (不要用 wind finderiv)
# 错: wind finderiv 合入修正报告, 前视偏差
# 对: RiceQuant 财务 / 财务因子 matrix
```

## 财务数据口径 (EBIT/FCFF 计算公式)

Wind 的 EBIT/FCFF 使用**教科书标准公式**, 与 RiceQuant 的口径有系统性差异:

### EBIT

```
Wind:      EBIT = 利润总额 + 利息支出(毛额, 含资本化利息)     ← 标准定义
RiceQuant: EBIT = 利润总额 + 财务费用(净额, 已扣利息收入)     ← 保守口径
差异来源: 利息收入未扣除 + 资本化利息加回
```

实测 (中国石油 2024):
- Wind EBIT = 2625 亿, RiceQuant EBIT = 2534 亿, 差 91 亿 (3.5%)
- 差额 ≈ financing_interest_expense(207) - financing_expense(126) = 81 亿 + 资本化利息 ~3 亿

### FCFF (free_cash_flow)

```
Wind:      FCFF = OCF - CapEx + Interest×(1-t)                 ← 教科书 (Damodaran) 定义
RiceQuant: FCFF = OCF - CapEx (不加回利息)                     ← 实质接近 FCFE
差异来源: Wind 加回税后利息 (使 FCFF 代表全部资本提供者可用的现金流)
```

实测 (中国石油 2024):
- Wind FCFF = 1096 亿, RiceQuant FCFF = 960 亿, 差 137 亿 (12.5%)
- 差额 ≈ Interest×(1-t) = 207×(1-0.24) = 158 亿 (近似)

### 使用场景

| 需求 | 使用 Wind finderiv | 使用 RiceQuant |
|------|-------------------|----------------|
| DCF 估值 (绝对值) | ✅ 标准 FCFF | ❌ 偏小, 非标准定义 |
| EV/EBITDA 估值 | ✅ EBIT 包含利息收入 | ⚠️ 可用但偏保守 |
| 因子排序 (截面相对) | ✅ 可用 | ✅ 可用 (内部一致) |
| PIT 回测 | ❌ 前视偏差 (修正合入) | ✅ 使用 RiceQuant 财务 / 财务因子 matrix |

### 字段映射 (Wind ↔ RQ)

关键字段名对照 (数值完全一致, 仅名称不同):

| Wind 字段 | RQ 字段 | 中文 |
|-----------|---------|------|
| tot_assets | total_assets | 总资产 |
| tot_liab | total_liabilities | 总负债 |
| tot_oper_rev | revenue | 营业总收入 |
| oper_profit | profit_from_operation | 营业利润 |
| net_profit_excl_min_int_inc | net_profit_parent_company | 归母净利润 |
| s_fa_eps_basic | basic_earnings_per_share | 基本EPS |
| net_cash_flows_oper_act | cash_flow_from_operating_activities | 经营活动现金流 |
| monetary_cap | cash_equivalent | 货币资金 |
| less_oper_cost | cost_of_goods_sold | 营业成本 |
| less_selling_dist_exp | selling_expense | 销售费用 |

完整 96 对映射见 `.cache/dq_reports/rq_to_wind_field_mapping.json`

## 字段索引

详见 [[raw/wind/FIELD_INDEX|FIELD_INDEX]]

## 约定

- **编码**: `wind_code` (如 `600519.SH`)，Wind 原始字段 S_INFO_WINDCODE，导出时自动转 lower_snake_case
- **日期**: 原始 VARCHAR(8) YYYYMMDD，导入时转为 datetime
- **字段名**: 全小写 (Wind 原始 UPPER_SNAKE_CASE 自动转换)
- **数据库兼容**: Oracle 11.x，SQL 使用 SUBSTR/ROWNUM 等兼容语法
- **剔除内部字段**: OBJECT_ID, OPDATE, OPMODE, SEC_ID 不导出
