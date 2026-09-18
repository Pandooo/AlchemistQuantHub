# Matrix Schema 标准 — 双 Index 规范

> 本文件是 `raw_to_matrix.convert()` 和 `validate_raw_header.py` 的权威参考。
> 所有 data skill 的 README header 构建必须遵循本规范。

---

## 1. 核心设计

所有带时序 (T) 的 matrix 统一使用 **MultiIndex(ann_date, biz_date)** 作为行索引:

- **ann_date** (事件/公告/可见日期): 数据何时发生或可被观察者获知，用于 PIT 截断
- **biz_date** (数据截止/归属日期): 数据描述的业务时间点，例如财报报告期、预测年度

对于行情等 `ann_date == biz_date` 的数据, 两层 index 值相同 (架构统一性优先)。

消费时, `MatrixAdapter.get_matrix(name, T=截面日期)` 自动执行:
1. `ann_date <= T` 切片 (PIT 安全)
2. `groupby(biz_date).last()` (每个数据归属期取最新可见版本)
3. 返回 `index=biz_date` 的单 index DataFrame

---

## 2. Raw README.md Header 格式

每个 raw 数据集的 README.md 顶部必须包含 YAML frontmatter:

```yaml
---
matrix_schema:
  ann_date_col: infopubldate     # raw 中的事件/公告/可见日期列名
  biz_date_col: enddate          # raw 中的数据截止/归属期列名
  symbol_col: secu_code          # 资产代码列名
  form: OTV                      # 数据形态 (OTV/OOTV/OTTV/OTIV/OV)
  field_roles:                   # 可选; 用于多对象/状态/指标型 raw 的精确映射
    ann_date: infopubldate
    biz_date: enddate
    object1: index_code
    object2: member_code
    indicator: field_name
    value: field_value
    start_date: indate
    end_date: outdate
  missing_semantics: unknown | explicit_absent
  state_semantics: observation | interval_state | snapshot_state
  vendor_computed: false
---
```

### 字段说明

| 字段 | 含义 | 必填 | 默认值 |
|------|------|------|--------|
| `ann_date_col` | 事件/公告/可见日期列名 | 是 (非 OV) | — |
| `biz_date_col` | 数据截止/归属期列名 | 是 (非 OV) | — |
| `symbol_col` | 资产代码列名 | 是 | — |
| `form` | 数据形态 | 是 | — |
| `field_roles` | 字段角色映射, 用于 object1/object2/indicator/value/start/end 等复杂结构 | 否 | — |
| `missing_semantics` | 缺失值语义: unknown 或 explicit_absent | 否 | unknown |
| `state_semantics` | 观测/区间状态/快照状态语义 | 否 | observation |
| `vendor_computed` | 字段是否为供应商已计算口径 | 否 | false |

兼容规则: 旧 header 的 `ann_date_col` / `biz_date_col` / `symbol_col` 仍有效; 新 header 可用 `field_roles.ann_date` / `field_roles.biz_date` / `field_roles.symbol` 表达同样含义。两者同时存在时, `field_roles` 优先。

### 特殊情况

**年份型 biz_date** (一致预期 con_year / fiscal_year):
```yaml
matrix_schema:
  ann_date_col: con_date
  biz_date_col: con_year          # 整数年份, raw_to_matrix 自动转 YYYY-12-31
  biz_date_is_year: true          # 标记年份→年末日期转换
  symbol_col: stock_code
  form: OTV
```

**季度型 biz_date** (财报 quarter):
```yaml
matrix_schema:
  ann_date_col: info_date
  biz_date_col: quarter           # 2020q1 / 2020Q1
  biz_date_is_quarter: true       # 标记季度→季末日期转换
  symbol_col: secu_code
  form: OTV
```

**OV 快照** (无时序):
```yaml
matrix_schema:
  symbol_col: secu_code
  form: OV
```

---

## 2b. member / 区间型表 (2026-09-18 用户裁定)

### 问题

指数成分、基金板块归属、行业分类、跟踪指数这类表, 供应商存的是**区间压缩**形态:

```
[主代码(pk), 成分代码(pk), 纳入日(pk), 剔除日(pk), 其他]
```

一行覆盖一段时期。而 `ann_date_col` / `biz_date_col` / `symbol_col` 这套
「各一列 + 一个代码轴」的模型**表达不了区间** —— 硬塞会出两种错:

- 拿纳入日当 `ann_date` 而不展开区间 → 成分只在纳入当天"存在", 之后全空
- 当成 OV 静态快照 → 成分变动历史整个丢掉

**区间是事件数据的压缩存储**; 逐日消费前必须先解压成「发生日的完整成分」:

```
[主代码(pk), 成分代码(pk), 有变动交易日(pk), 该日权重(如有), 其他列]
```

### header 写法

```yaml
matrix_schema:
  form: OOTV
  storage: interval              # interval | daily —— 这张表**当前**的物理形态
  state_semantics: interval_state
  field_roles:
    object1: s_info_windcode     # 主代码 (指数 / 基金 / 板块)
    object2: s_con_windcode      # 成分代码
    start_date: s_con_indate     # 区间起 (纳入日)
    end_date: s_con_outdate      # 区间止 (剔除日; 空 = 至今)
    value: s_con_weight          # 成分权重等数值列; 没有就省略
  expand:                        # 区间 → 逐日 的中间层
    to: daily
    calendar: wind/AShareCalendar
    grain: change_days           # change_days (仅变动日) | all_trading_days
    persist: false               # ★ 中间层**不落数据表**, 只在构建时存在
  downstream_layouts:            # 下游可选结构, 由消费场景挑 (可多选)
    - a_primary_per_matrix
    - c_dual_column_index
```

### 三种下游结构 —— 区别只在两个代码 pk 放在 matrix 的哪个位置

| id | 主代码位置 | 成分代码位置 | 单元格 | 适用 | 代价 |
|---|---|---|---|---|---|
| **a_primary_per_matrix** | matrix **名字**里 | 列轴 | 是否成分 / 权重 | 宽基指数历史成分; **回测域限定** | 一个主代码一个 matrix, 主代码多了就是很多 matrix |
| **b_rank_third_index** | 列轴 | 成分**序号 1..N** 作第三层 index | 权重数值, 或标的名 | 基金前十大重仓这类**定长**成分 | 只适合成分个数固定的场景 |
| **c_dual_column_index** | 列轴第一层 | 列轴第二层 | 数值 | 信息量最大, 一张表看全 | 表极宽, **严重吃资源; 列数 > 5 万不得使用** |

> `a` 与 `c` 的差别不是"哪个更好", 是**下游要什么**: 回测域限定只需要"这个指数当天有哪些成分"
> → 走 a; 要同时对比几十个主代码的成分权重 → 才值得付 c 的代价。

### 校验规则

`storage: interval` 时:

- 必填 `field_roles.object1` / `object2` / `start_date`
- **不要求** `ann_date_col` / `biz_date_col` / `symbol_col` —— 它们是展开之后才有的,
  写在区间表的头上只会误导
- 必填 `expand.calendar` 与 `expand.grain`
- `downstream_layouts` 至少一项, 取值限于上表三个 id

单代码的区间状态表 (ST 区间、曾用名区间这类, 没有"成分代码") 用
`state_semantics: interval_state` + `start_date` / `end_date`, 但 `object2` 留空。

---

## 3. 跨数据源列名映射表

### gild (聚源)

| 数据集 | ann_date_col | biz_date_col | symbol_col | ann==biz |
|-------|-------------|-------------|-----------|---------|
| cn_eq_stock_quote_1d | trading_day | trading_day | secu_code | yes |
| cn_eq_stock_valuation_1d | tradingday | tradingday | secucode | yes |
| cn_eq_stock_fininfo/{bs,is,cf}/pit | infopubldate | enddate | secu_code | no |
| cn_eq_stock_fininfo/is/q | infopubldate | enddate | secu_code | no |
| cn_eq_stock_fininfo/is/ttm | infopubldate | enddate | secu_code | no |
| cn_eq_stock_fininfo/derived/pit | infopubldate | enddate | secu_code | no |
| cn_eq_stock_industry | infopubldate | infopubldate | secucode | yes |
| cn_eq_stock_st | infopubldate | specialtradetime | secucode | no |
| cn_eq_stock_suspension | infopubldate | suspenddate | secucode | no |
| cn_eq_stock_dividinfo | infopubldate | exdividate | secucode | no |
| cn_eq_stock_top10holders | infopubldate | enddate | secucode | no |
| cn_eq_stock_consensus | caldate | forecastyear | secucode | no (year) |
| cn_fund_portfolio_detail | infopubldate | reportdate | stockcode | no |
| cn_eq_stock_adj_factor | ex_divi_date | ex_divi_date | secu_code | yes |
| cn_eq_stock_capflow_1d | trading_day | trading_day | secu_code | yes |
| cn_eq_stock_basicinfo | — | — | secu_code | OV |

### ricequant (米筐)

| 数据集 | ann_date_col | biz_date_col | symbol_col | ann==biz |
|-------|-------------|-------------|-----------|---------|
| cn_cs_quote_1d | date | date | secu_code | yes |
| cn_cs_fin/{is,bs,cf}/ALL | info_date | quarter (→enddate) | secu_code | no |
| cn_cs_adj_factor | announcement_date | ex_end_date | secu_code | no |
| cn_cs_consensus_indicator | date | fiscal_year | secu_code | no (year) |

### gogoal (朝阳永续)

| 数据集 | ann_date_col | biz_date_col | symbol_col | ann==biz |
|-------|-------------|-------------|-----------|---------|
| consensus/cn_eq_consensus | con_date | con_year | stock_code | no (year) |

### wind

| 数据集 | ann_date_col | biz_date_col | symbol_col | ann==biz |
|-------|-------------|-------------|-----------|---------|
| cn_eq_stock_consensus_* | est_dt | est_report_dt | wind_code | no |

---

## 4. 示例

### 行情 (ann == biz)

```yaml
---
matrix_schema:
  ann_date_col: trading_day
  biz_date_col: trading_day
  symbol_col: secu_code
  form: OTV
---
```

### PIT 财务 (ann != biz)

```yaml
---
matrix_schema:
  ann_date_col: infopubldate
  biz_date_col: enddate
  symbol_col: secu_code
  form: OTV
---
```

### 一致预期 (年份型 biz_date)

```yaml
---
matrix_schema:
  ann_date_col: con_date
  biz_date_col: con_year
  biz_date_is_year: true
  symbol_col: stock_code
  form: OTV
---
```

### 快照 (OV)

```yaml
---
matrix_schema:
  symbol_col: secu_code
  form: OV
---
```
