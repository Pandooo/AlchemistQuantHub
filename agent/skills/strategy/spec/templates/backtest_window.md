# SPEC SPEC.9 回测窗口模板

> **使用**: 填入 SPEC.md SPEC.9 回测窗口章节, 定义策略回测的时间区间和初始资金. StrategyRunner 从此 section 提取参数.

```markdown
## 9 回测区间与预期

| 参数 | 值 | 说明 |
|------|-----|------|
| 样本内起始 | {start_date} | 格式 YYYY-MM-DD |
| 样本内结束 | {end_date} | 格式 YYYY-MM-DD |
| 初始资金 | {initial_cash} | 单位: 元, 默认 10,000,000 |
| 基准指数 | {benchmark} | 如 000985.XSHG (中证全指) |
```

## StrategyRunner 提取规则

StrategyRunner._parse_spec_params() 从 SPEC.9 提取:
- `start_date` / `end_date`: 扫描 "样本内起始" / "样本内结束" 行
- `initial_cash`: 扫描 "初始资金" 行, 解析数字 (支持逗号分隔: 10,000,000)
- `benchmark`: 扫描 "基准" 行, 提取 .XSHG / .XSHE 后缀的代码
