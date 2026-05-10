# QUALITY_VALUE_BLEND — 行情融合示例因子

## 0. 来源

- 来源类型: `matrix_derived` (基于 matrix 直接衍生, 非研报复现)
- 物理迁移自: CyberQuant `factors/d/cn_stock/value/quality_value_blend.py`
- 作者: lty
- 版本: v1 (M2 物理迁移自 CQ v0.3.0)

## 1. 业务定义

用动量、换手率和自由流通市值构造的市场风格示例因子。

## 2. 公式 / 实现

见 `factor.py` 的 `Factor.calc(data)` 方法。

## 3. 数据依赖

见 `factor.py` 的 `Factor.dependencies` 类属性。M2 F3 数据环境合约见下文。

## 4. 数据环境 (★ M2 F3)

```yaml
matrix_inputs:               # 直接依赖的 matrix 字段
  - field_code:               # 字段名 (走 quant_core.data.field_registry)
cache_inputs: []              # 依赖的其他因子 cache (M2: from_matrix_derive 默认无)
cache_outputs:                # 本因子产出 cache 路径
  - "lty_factor_quality_value_blend/score.parquet"
prevent_self_loop: true       # DAG 强制 (cache_outputs ∩ cache_inputs == ∅)
```

## 5. 验证锚点

(待 align skill 跑完后填: 锚定日期 / IC / IR / 覆盖率)

## 6. 已知局限

(待 dq.check 跑完后填)
