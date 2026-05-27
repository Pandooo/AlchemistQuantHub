# 因子评估指标体系

> physics-align 与 backtest (FactorRunner) 共用的指标定义。

## IC 类指标

### Spearman RankIC
- **定义**: 每个截面日期, 因子值排名与 T+1 收益率排名的 Spearman 相关系数
- **计算**: `quant_core.scorer` 内部实现 (FactorRunner 间接调用)
- **汇总**: IC_mean = mean(IC_series), ICIR = IC_mean / std(IC_series)

### 行业中性 IC
- **定义**: 行业内部 RankIC 的行业等权均值
- **门槛**: 行业 IC > 0 的行业占比 ≥ 50%

### IC Decay Profile
- **定义**: 因子值与 T+k 收益率的 IC, k 从 -2 到 +10
- **用途**: 检测未来函数 (k<0 时 IC 不应显著) 和信号衰减速度

## 分组回测指标

### 10 组等频分组
- **方法**: 每个截面日期按因子值等频分 10 组 (FactorRunner 标准流程)
- **产出**: `rounds/r{N}/factors/{FACTOR_CODE}/group_return.csv`

### Monotonicity (单调性)
- **计算**: `|spearmanr([1..10], group_mean_returns)|`
- **含义**: 1.0 = 完美单调, 0.0 = 无序

### 多空年化收益
- **计算**: `(G10 - G1).mean() * 252` (日频)

## Alpha 纯度 (截面 OLS)

每个截面日期 t, 执行截面回归:
```
factor_i = α + β₁·SIZE_i + β₂·BP_i + ... + β₇·BETA_i + ε_i
```
取残差 ε 作为纯 alpha 信号, 对残差计算 IC/ICIR。

**关键规则**:
- **必须用截面回归** (逐日 cross-sectional OLS), 禁止时序回归
- Barra 7 因子: SIZE, BP, MOMENTUM, RESVOL, LIQUIDITY, REVERSAL, BETA

## 覆盖度

- **计算**: `non_null_count / total_stocks`
- **pv 门槛**: ≥ 80%
- **fd/ae 门槛**: ≥ 60%

## Lag 鲁棒性 (基本面专用)

- **计算**: `ICIR(factor_lag_k) / ICIR(factor_lag_0)`
- **门槛**: lag1~3 ICIR 保持率 ≥ 80%

## FDR 校正

- **方法**: Benjamini-Hochberg
- **用途**: physics-improve 同一论文产出多个变体时, 控制假阳性率
- **门槛**: FDR-adjusted p-value < 0.05
