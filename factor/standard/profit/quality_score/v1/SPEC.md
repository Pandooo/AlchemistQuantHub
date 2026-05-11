# QUALITY_SCORE — 质量得分

## 0. 来源

- 来源类型: `matrix_derived` (基于 matrix 直接衍生, 非研报复现)
- 物理迁移自: CyberQuant `factor_runtime/data_fields/items/quality_score.py` (CQ 当 data_field; AQH 改建为合成因子)
- 作者: lty
- 版本: v1 (M2 重建自 CQ v0.1.0)

## 1. 业务定义

ROE、毛利率、净利率三个盈利指标做截面 zscore 后等权合成。

## 2. 公式 / 实现

```
QUALITY_SCORE = ( CSZSCORE(roe_ttm) + CSZSCORE(gpm_ttm) + CSZSCORE(npm_ttm) ) / 3
```

见 `factor.py` 的 `Factor.calc(data)` 方法。

## 3. 数据依赖

见 `factor.py` 的 `Factor.dependencies` 类属性 — 直接消费 3 个 matrix 字段 (roe_ttm / gpm_ttm / npm_ttm)。

## 4. 数据环境 (★ M2 F3)

```yaml
matrix_inputs:
  - roe_ttm
  - gpm_ttm
  - npm_ttm
cache_inputs: []                                  # 不依赖其他因子 cache (matrix-only 路径)
cache_outputs:
  - "lty_factor_quality_score/score.parquet"
prevent_self_loop: true
```

## 5. 验证锚点

(待 align skill 跑完后填: 锚定日期 / IC / IR / 覆盖率)

## 6. 已知局限

- 三个分量同样权重, 未做行业中性 / 市值中性 (留 quality_score_v2 演练)
- 与 CQ 一致, std=0 或 valid<2 时返回 0 而非 NaN
