# SPEC §5/§6 股票池与约束模板

> **使用**: 填入 SPEC.md §5 股票池 + §6 约束章节. StrategyRunner 从这两个 section 提取 universe 和 constraints_mode.

## §5 股票池模板

```markdown
## §5 数据合约与股票池

### 数据依赖

| 数据名 | matrix 名 | 字段 | 用途 | 时间覆盖 |
|--------|----------|------|------|---------|
| {数据描述} | {matrix_name} | {field} | {用途} | {start}~{end} |

### 股票池

- **pool**: `{HS300 | CSI500 | CSI1000 | ZZ800 | custom}`
- **pool_source**: `{matrix_name 或 "指定列表"}`
- **explicit_symbols**: `[]`   ← custom 模式填; 指数池留空
```

## §6 约束模式模板

```markdown
## §6 约束与风控

| 约束 | 值 | 说明 |
|------|-----|------|
| constraints_mode | `{realistic | simple | none}` | realistic=含换手/费率/涨跌停; simple=仅费率; none=无约束 |
| max_weight | {max_weight} | 单只最大权重, 如 0.10 |
| turnover_limit | {turnover_limit} | 单次调仓最大换手, 如 0.30 |
| stamp_tax | {stamp_tax} | 印花税, 如 0.001 |
| commission | {commission} | 佣金, 如 0.0003 |
```

## StrategyRunner 提取规则

- `universe`: 从 §5 的 pool 行提取指数名 → 映射到成分股列表
- `constraints_mode`: 从 §6 的 constraints_mode 行提取 realistic/simple/none
