# 标准化报告 — {{FACTOR_CODE}}

> Origin: {{ORIGIN}} | Style: {{STYLE}} | Version: v{{VERSION}} | 日期: {{DATE}}

## 入库路径

```
.data/factor/code/{{STYLE}}/{{FACTOR_CODE_LOWER}}/v{{VERSION}}/
└── factor.py
```

## 前置条件检查

| 条件 | 状态 | 说明 |
|------|------|------|
| align(full) 通过 | {{ALIGN_STATUS}} | {{ALIGN_DETAIL}} |
| backtest PASS | {{BACKTEST_STATUS}} | {{BACKTEST_DETAIL}} |
| 差距 < 5% | {{GAP_STATUS}} | {{GAP_DETAIL}} |

## AST 拆散

| 项目 | 值 |
|------|-----|
| 源 Factor 类数 | {{SOURCE_CLASS_COUNT}} |
| 拆散后独立包数 | {{STANDARD_PACKAGE_COUNT}} |
| 共享 imports 保留 | {{SHARED_IMPORTS}} |

## verify_standard 检查

| # | 检查项 | 状态 |
|---|--------|------|
| 1 | 必需文件 (factor.py) | {{V1}} |
| 2 | P11 合规 (无外部仓库依赖) | {{V2}} |
| 3 | 实体元数据完整性 | {{V3}} |
| 4 | incremental_ready | {{V4}} |
| 5 | DepGraph 无循环 | {{V5}} |
| 6 | cache 产物就绪 | {{V6}} |
| 7 | StateIndex 已更新 | {{V7}} |

## 派生链更新

- [ ] StateIndex 已扫描更新
- [ ] result 域已初始化

## Barra 风格分类

{{BARRA_CLASSIFICATION}}
