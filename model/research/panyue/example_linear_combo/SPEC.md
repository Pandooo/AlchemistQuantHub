# SPEC — example_linear_combo (示例 model, 不入 standard)

> **status**: D5 端到端 demo, 仅用于验证 model 域骨架可走通; 不期望真正 align PASS.
> **beta**: 接口可能变, 本 SPEC 为示意.

## §0 来源

D5 起步切片端到端示例. 不复现具体研报, 用 2 个常见因子做 linear 等权组合.

## §1 经济逻辑

简单 linear 组合: 短期动量 (MOM_20) + 反向波动率 (-VOL_60).
- 假设: 高动量 + 低波动 同时成立的股票, 短期 (h=21) 表现优于单因子排序
- 预期来自维度: MOM 的趋势效应 + VOL 的低波因子效应叠加 (非完全独立, 但协方差 < 1)

## §2.1 header

- model_code: `EXAMPLE_LINEAR_COMBO`
- model_name: `示例线性组合 model`
- author: `panyue`
- version: `0.1.0`
- category: `equity_alpha`
- market: `cn_eq`
- frequency: `daily`
- description: `D5 端到端示例 — MOM_20 + (-VOL_60) 等权 linear`

## §2.2 D1 业务语义

- theme: `momentum_x_volatility`
- sub_logic: `cross_factor_combo`
- variable_classes: `("price",)`
- factor_structure: `linear`

## §3 因子集 + 算法

| factor_code | version | normalize | weight (init) | rationale |
|---|---|---|---|---|
| MOM_20 | "" (示意, 实际入 standard 必填) | rank | +0.5 | 短期动量 |
| VOL_60 | "" | zscore | -0.5 | 反向波动率 |

- scorer_hint: `linear`
- 组合规则: `score = 0.5 * rank(MOM_20) - 0.5 * zscore(VOL_60)`
- (训练后 hyperparameters.weights 由 model-train 重新估计, 此处给初值)

## §4 训练 / 评估窗

- 训练窗: 2018-01-01 ~ 2022-12-31
- 评估窗: 2023-01-01 ~ 2024-12-31
- horizons: (1, 5, 21)
- 滚动训练: 否 (固定窗示意)

### §4.3 锚点期望 (示意, 不强校验)

| h | peer_delta_ic_top3 期望 | 偏差容忍 |
|---|---|---|
| 1 | ≥ 0.005 | ±50% |
| 5 | ≥ 0.008 | ±30% |
| 21 | ≥ 0.010 | ±20% |

> demo 性质 — 实际数值取决于 D6 真实 IC 计算, D5 evaluate 返回 NaN, align 跳过比对.

## §5 raw matrix 依赖

无 (纯 factor_combo, 不走 hybrid).

## §6 前视清单

- 训练窗 (~2022-12-31) 严格 < 评估窗 (2023-01-01~), 不交叉 ✓
- MOM_20 / VOL_60 内部已防前视 (factor 域校验) — model 层不重复检查
- normalize (rank / zscore) 跨截面操作, 不引入未来信息 ✓

## §7 备注

本 SPEC 用于 D5 端到端冒烟, 不入 standard 库. 实际入库 model 需:
1. SPEC §3 source_factors 版本号锁定到 standard (e.g. MOM_20:v2)
2. align hard gate PASS (D6 接入真实评估后)
3. peer_delta_ic_top3 真实 > 期望
