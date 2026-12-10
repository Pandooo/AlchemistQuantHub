# Construct 摘要 — {{FACTOR_NAME}}

> 用户: {{USER}} | 轮次: r{{N}} | 日期: {{DATE}}

## Checkpoint 结果

| 检查点 | 状态 | 详情 |
|--------|------|------|
| CP0 (validate_factor AST) | {{CP0_STATUS}} | {{CP0_DETAIL}} |
| CP1 (数据 dry-load) | {{CP1_STATUS}} | {{CP1_DETAIL}} |
| CP2 (5-bar smoke) | {{CP2_STATUS}} | {{CP2_DETAIL}} |

## Factor 类概览

| Factor Code | Category | Version | Dependencies |
|-------------|----------|---------|--------------|
| {{FC}} | {{CATEGORY}} | {{VERSION}} | {{DEPS}} |

## 拓扑层次

{{TOPOLOGY_LAYERS}}

## 数据本质检

{{DATA_SANITY_CHECK}}

## 下一步

- [ ] `/auto-factor:backtest {{FACTOR_NAME}}` — score 计算 + 标准回测产物（云上大计算经 `/auto-aliyun:aliyun-cloud-run`）
