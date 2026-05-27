# 物理因子质量标准

> physics-align full 模式的指标门控参考。与 auto-factor-replicate 的 backtest 量级门控 + verify_standard 等价。

## 门控指标 (pv 分支)

| 指标 | standard 门槛 | 说明 |
|------|-------------|------|
| RankIC (Full) | ≥ 0.03 | Spearman Rank IC 全样本均值 |
| ICIR (Full) | ≥ 1.5 | IC / std(IC), 稳定性指标 |
| Monotonicity | ≥ 0.8 | 10 组分组收益单调性 |
| Alpha Purity (t-stat) | > 2.0 | 截面 OLS 去 Barra 后残差 Alpha 显著性 |
| Alpha Purity (R²) | < 0.3 | 不是已知风险因子的变装 |
| OOS Decay | ≤ 30% | (Train_ICIR - Test_ICIR) / Train_ICIR |

## 门控指标 (fd/ae 分支)

基本面因子采用更宽松的 ICIR 门槛 + 更严格的稳定性要求:

| 指标 | standard 门槛 | 说明 |
|------|-------------|------|
| RankIC (Full) | ≥ 0.03 | 月频截面 IC |
| ICIR (Full) | ≥ 1.0 | 月频 ICIR, 门槛低于日频 |
| Monotonicity | ≥ 0.85 | 更高单调性要求 |
| Alpha Purity (t-stat) | > 2.0 | 去 Barra 残差 Alpha |
| Lag 鲁棒性 | lag1~3 ICIR ≥ 0.8× | 延迟 1-3 期仍有效 |

## Barra 暴露警示

| Barra 因子 | |β| > 0.3 时 | 处理 |
|-----------|------------|------|
| SIZE | 可能是小市值溢价 | 市值中性化后重测 |
| BP | 可能是价值溢价 | 需证明独立于 BM |
| MOMENTUM | 可能是动量溢价 | 与动量相关性 > 0.5 则降级 |
| RESVOL | 可能是低波溢价 | 波动率中性化后重测 |
| LIQUIDITY | 可能是流动性溢价 | 换手率中性化后重测 |
| REVERSAL | 关注短期反转 | 检查持仓周期匹配 |
| BETA | 可能是低 Beta 溢价 | Beta 中性化后重测 |

高暴露 ≠ 无效, 但需在 ALIGN_REPORT 中显式声明并给出物理解释。

## OOS 三段划分 (参考)

| 段 | 时间范围 | 用途 |
|----|---------|------|
| Train | 2018-01 ~ 2021-12 | 参数调优、信号发现 |
| Val | 2022-01 ~ 2022-12 | 早期验证、过拟合检测 |
| Test | 2023-01 ~ 2024-12 | 最终评判 |

Train 表现好但 Test 衰减 > 30% → 过拟合嫌疑, physics-align 应建议回退到 physics-improve。
