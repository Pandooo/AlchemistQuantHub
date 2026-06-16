# SPEC.5/SPEC.6 数据合约与回测约束模板

> **使用**: 填入 SPEC.md 5 数据合约 + 6 回测约束章节. StrategyRunner 从 SPEC.5-SPEC.7 自动提取全部参数.

## SPEC.5 数据合约模板

```markdown
## 5 数据合约

### 5.1 universe + 数据源

- **universe**: {沪深 A 股全市场 | HS300 | CSI500 | 自定义列表}
- **数据源**: {ricequant | gild | ...}

### 5.2 字段映射 (matrix → rqalpha 字段 / 信号计算)

| 用途 (步骤) | rqalpha/计算字段 | matrix unique_name | 状态 | 元数据要点 |
|---|---|---|---|---|
| 撮合 - open | `open` | `{source}_cn_eq_stock_quote_1d_open` | ✅/[缺] | {说明} |
| 撮合 - high | `high` | `{source}_cn_eq_stock_quote_1d_high` | ✅/[缺] | |
| 撮合 - low | `low` | `{source}_cn_eq_stock_quote_1d_low` | ✅/[缺] | |
| 撮合 - close | `close` | `{source}_cn_eq_stock_quote_1d_close` | ✅/[缺] | |
| 撮合 - volume | `volume` | `{source}_cn_eq_stock_quote_1d_volume` | ✅/[缺] | |
| 撮合 - total_turnover | `total_turnover` | `{source}_cn_eq_stock_quote_1d_total_turnover` | ✅/[缺] | |
| 撮合 - prev_close | `prev_close` | `{source}_cn_eq_stock_quote_1d_prev_close` | ✅/[缺] | |
| 撮合 - adj_factor | `adj_factor` | `{source}_cn_eq_stock_quote_1d_adj_factor` | ✅/[缺] | |
| 信号计算 - {step} | `{field}` | `{matrix_name}` | ✅/[缺] | {说明} |
| benchmark {名称} | (StrategyRunner 自动发现) | `{source}_cn_eq_index_quote_1d_close_{index}` | ✅/[缺] | StrategyRunner 根据 SPEC.9 benchmark obid 自动搜索含该指数的 index close matrix |
```

> **解析规则**: StrategyRunner 从表格中提取 rqalpha 标准字段 (open/high/low/close/volume/total_turnover/prev_close/adj_factor) → `stock_fields` dict. "用途"列含 "index"/"benchmark" 的行 → `index_fields` dict. benchmark 的 index_fields 也可由 StrategyRunner 根据 benchmark obid 自动发现.

## SPEC.6 回测约束模板

```markdown
## 6 回测约束声明

**目标模式**: `{realistic | optimistic | strict}`

### 6.1 价格约束 (PriceLimitConfig)

- mode: `{off | matrix | derived}`
- {matrix 模式}: limit_up_field: `{matrix_name}` / limit_down_field: `{matrix_name}`
- {derived 模式}: 按板别 prev_close × % 推算 (PriceLimitConfig 内置 board_pcts)
- **偏差方向 (off 时)**: {说明}

### 6.2 撮合约束 (SuspensionConfig + volume_limit_pct + slippage_bps)

- suspension.mode: `{off | matrix | derived_zero_volume}`
- suspension.field: `{matrix_name}`
- volume_limit_pct: `{0.10 | None}`
- slippage_bps: `{0 | 2}`
- **偏差方向 (off 时)**: {说明}

### 6.3 universe 过滤 (STConfig + DelistConfig)

- st.mode: `{off | matrix}`
- st.field: `{matrix_name}`
- delist.mode: `{off | matrix}`
- delist.field: `{matrix_name}`
- **偏差方向 (off 时)**: {说明}

### 6.4 分红 / 拆股 (DividendConfig + SplitConfig)

- dividend.mode: `{off | matrix}`
- dividend.matrix_name: `{matrix_name}`
- split.mode: `{off | matrix}`
- split.matrix_name: `{matrix_name}`

### 6.5 commission 设置

- 交易费率: 平台铁律 (CLAUDE.md P13) — 单边千 1.5 (0.0015), 买卖对称、含印花税、纯比例, round-trip = 0.003
- 落地: `RQAlphaPlusRunner(use_flat_rate_cost=True)` 统一注入, **SPEC 不声明 commission_multiplier**
- 与报告目标费率的偏差: {报告 X vs 铁律 30bps round-trip, 只记录方向}

### 6.6 extra_mods (rqalpha mod 覆盖)

{如无需覆盖则省略本节}

extra_mods Python 代码块 (StrategyRunner 用 ast.literal_eval 安全解析):

\`\`\`python
extra_mods = {
    "sys_transaction_cost": {"pit_tax": True},
}
\`\`\`
```

## StrategyRunner 提取规则

| 参数 | SPEC 来源 | 解析方式 |
|---|---|---|
| start_date / end_date | SPEC.9 "起止时间" 或表格行 | 正则提取日期 |
| initial_cash | SPEC.9 "初始资金" | 正则提取数字 |
| benchmark | SPEC.9 "基准" | 正则提取 obid |
| frequency | SPEC.9 或 SPEC.7 "frequency" | 正则提取 |
| stock_fields | SPEC.5.2 表格 (rqalpha 标准字段行) | 解析 markdown 表格 |
| index_fields | SPEC.5.2 表格 (index/benchmark 行) 或自动发现 | 解析 markdown 表格 / glob+列匹配 |
| constraints | SPEC.6.1-6.4 子节 (按 ConfigName 定位) | `_parse_constraints_section()` |
| commission_multiplier | SPEC.6.5 `commission_multiplier: \`值\`` | 正则提取 |
| extra_mods | SPEC.6.6 Python 代码块 `extra_mods = {...}` | `ast.literal_eval` |
| matching_type | SPEC.7 "matching_type" | 正则提取 |
