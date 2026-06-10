# Barra 风格分类指南

> 本文档说明 `classify_by_barra.py` 的分类逻辑和判定标准。

## 分类流程

1. 读取 `.data/factor/code/_tags_schema.yaml` 中每个 style 的 reference 定义
2. 对目标因子 score 与每个 style reference 计算三个指标:
   - **月度截面 Rank IC**: 因子 score 与 reference score 的 Spearman 相关系数月均值
   - **OLS Beta**: 因子收益 ~ reference 收益 的回归斜率
   - **暴露 Z-Score**: 因子在 reference 方向上的标准化暴露度
3. 综合三个指标判定风格归属

## 风格类别

| Style | 描述 | Reference 公式 | 来源 |
|-------|------|---------------|------|
| momentum | 动量 | 过去 N 日收益率 | matrix |
| value | 价值 | EP_FY1 = EPS 一致预期 / 收盘价 | matrix + standard |
| size | 规模 | log(总市值) | matrix |
| volatility | 波动率 | 63 日滚动收益标准差 | matrix |
| reversal | 反转 | -5 日收益率 | matrix |
| beta | 市场 Beta | 252 日滚动 Beta | matrix |
| quality | 质量 | ROE / 资产质量 | standard |
| growth | 成长 | 营收/利润增长率 | matrix |
| liquidity | 流动性 | 换手率 / 成交额 | matrix |
| sentiment | 情绪/预期 | 分析师预期变动 | matrix + standard |
| other | 其他 | 无显著暴露时的默认分类 | - |

## 判定标准

- **显著暴露**: |Rank IC 月均| >= 0.05 且 |Z-Score| >= 1.5
- **主分类**: 暴露最显著的 style (IC * Z-Score 最大)
- **无显著暴露**: 所有 style 均不满足阈值 → 分类为 `other` (退出码 3)

## Reference 类型

| type | 说明 |
|------|------|
| `standard` | 引用已入库的 standard 因子 cache score |
| `matrix_derived` | 从 matrix 原始数据临时计算 (公式注册在脚本的 `_FORMULA_REGISTRY`) |
| `standard` + `fallback` | 优先用 standard, 不存在时回退到 matrix 临时算 |

## 输出

- **stdout**: 风格暴露表 + 主分类建议
- **barra_exposure.json**: 写入因子 cache 目录, 含完整暴露矩阵 + 分类建议
