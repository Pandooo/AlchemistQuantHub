# ALIGN_REPORT - rnn_multifreq_factor r2

> 生成时间: 2026-05-26
> 模式: full
> Round: r2
> 对齐对象: 东方证券《基于循环神经网络的多频率因子挖掘》表 8-14
> 本轮状态: Phase A 已完成, 5/5 因子仍被 backtest gate 标记为 SUSPECT

## 1. 口径说明

本轮 r2 是在修正模型时序、乱序推理、PIT 行业数据、复权因子与 vwap matrix 问题后重新训练得到的结果。因子值来自 `rounds/r2/factors/<FACTOR_CODE>/score.parquet`; 模型权重来自 `rounds/r2/checkpoints/{day,ms}/{uni,multi}/<year>/seed*.pt`。

对齐口径沿用 r1:

- 只对齐 day/ms 四个子因子与 day+ms 合成因子; 原文 l2 维度仍缺数据, 无法精确复现。
- 当前股票池为 all_market, 只能近似中证全指口径, 不能替代沪深300、中证500、中证1000历史成分池对账。
- `factor_quick_check.json` 内 ICIR 为年化口径; 与原文 `IC_IR` 对比时转回未年化口径。
- 收益图表口径为 AQH 标准低频 T+1: T 日因子、T+1 建仓, 持有到下一调仓日, 不计交易成本。

## 2. 总体结论

1. r2 修正后 day 因子的 RankIC 从 r1 的约 12.5% 降到约 8.5%, 说明前一轮 day 侧确实存在偏强风险, 修正是有效且必要的。
2. ms 因子的 RankIC 仍在 11.6%-11.8%, 接近但低于原文 13.1%-13.5%; MS bottom 端与原文接近, top 端一强一弱。
3. AVG RankIC 为 12.19%, 低于原文中证全指约 14.6%; 但多空年化仍高达 216.8%, 显著高于原文表 14 的约 32.6%。
4. 五个因子的 `leakage_audit.json` 均为 PASS, 但业务嗅探仍全部 HARD: 主要原因是多空年化和 Calmar 远高于通用阈值, 以及累计 IC 斜率过高。
5. 因此 r2 可进入 standard 的状态不是 `passed`, 而是 `accepted_with_residual`: 用户已要求继续标准化, 但 MANIFEST 必须保留“收益端异常强、需后续精确指数池与交易成本复核”的残差说明。

## 3. 表 8 - 单数据集子因子

| 子因子 | RankIC r2 | 原文 | 差值 | IC_IR r2 | 原文 | RankIC>0 r2 | 原文 | top 对冲年化 r2 | 原文 | bottom 对冲年化 r2 | 原文 |
|---|---:|---:|---:|---:|---:|---:|---:|---:|---:|---:|---:|
| RNN_DAY_UNI | 8.58% | 13.42% | -4.84pp | 0.80 | 1.41 | 80.52% | 90.85% | 64.07% | 32.09% | -33.26% | -54.07% |
| RNN_DAY_MULTI | 8.49% | 13.28% | -4.79pp | 0.80 | 1.42 | 81.17% | 91.50% | 60.62% | 31.72% | -31.09% | -57.85% |
| RNN_MS_UNI | 11.61% | 13.08% | -1.47pp | 1.23 | 1.33 | 90.26% | 89.54% | 35.90% | 31.59% | -52.08% | -58.49% |
| RNN_MS_MULTI | 11.82% | 13.46% | -1.64pp | 1.23 | 1.42 | 91.56% | 92.81% | 27.03% | 33.58% | -52.26% | -58.55% |

判定:

- day 侧 IC 显著低于原文, 但 top 收益仍约为原文 2 倍; 收益端偏强不能由 IC 偏高解释。
- ms 侧 IC 与原文更接近, bottom 端也接近; MS_MULTI top 偏低, MS_UNI top 略高。
- r2 的核心异常集中在“信号排序强度不算离谱, 但收益映射过强”。

## 4. r1 -> r2 收敛轨迹

| factor | r1 RankIC | r2 RankIC | ΔIC | r1 LS 年化 | r2 LS 年化 | r1 top 年化 | r2 top 年化 | 判定 |
|---|---:|---:|---:|---:|---:|---:|---:|---|
| RNN_DAY_UNI | 12.54% | 8.58% | -3.96pp | 234.25% | 138.30% | 79.32% | 64.07% | 收敛但仍偏强 |
| RNN_DAY_MULTI | 12.54% | 8.49% | -4.05pp | 217.61% | 125.42% | 69.69% | 60.62% | 收敛但仍偏强 |
| RNN_MS_UNI | 12.46% | 11.61% | -0.85pp | 156.07% | 171.91% | 29.51% | 35.90% | IC 接近, LS 仍偏强 |
| RNN_MS_MULTI | 12.90% | 11.82% | -1.08pp | 163.38% | 152.66% | 30.59% | 27.03% | 接近但 LS 偏强 |
| RNN_MULTIFREQ_AVG | 13.86% | 12.19% | -1.67pp | 270.65% | 216.76% | 87.12% | 60.38% | 明显收敛但未达标 |

## 5. 表 13/14 - 合成因子

当前 `RNN_MULTIFREQ_AVG` 是 day/ms × uni/multi 四路等权 zscore 合成, 不含 l2。

| 口径 | RankIC r2 | 原文中证全指 | 差值 | IC_IR r2 | 原文 | RankIC>0 r2 | 原文 |
|---|---:|---:|---:|---:|---:|---:|---:|
| 当前 4 路 AVG(day+ms × uni/multi) | 12.19% | 14.63% | -2.44pp | 1.25 | 1.46 | 91.56% | 92.16% |

| 口径 | top 对冲年化 r2 | 原文中证全指 | 差值 | 多空年化 r2 | 最大回撤 r2 | 原文最大回撤 |
|---|---:|---:|---:|---:|---:|---:|
| 当前 4 路 AVG(day+ms × uni/multi) | 60.38% | 32.61% | +27.77pp | 216.76% | -9.14% | -7.84% |

判定:

- AVG 的 IC 低于原文, 但 top 对冲收益仍约高 28pp。
- 最大回撤接近原文量级, 说明异常主要是收益斜率偏高, 不是极端回撤被错误抹平。
- 缺 l2 与缺指数成分池仍是未闭合口径; 但它们不能单独解释多空年化 2 倍以上的偏差。

## 6. 前视与数据安全审计

| 检查项 | r2 状态 | 结论 |
|---|---|---|
| leakage_audit | 5/5 PASS | 未发现 score 与 forward return 的直接错位/同日收益泄露 |
| checkpoint 完整性 | day/ms × uni/multi, 2017-2023, 每年 3 seed 完整 | 模型权重可复现 |
| 年份 seed manifest | 每个子模型 7 个 manifest | 可追踪训练年份与 seed |
| 低频 T+1 回测产物 | 5/5 存在 `standard_low_frequency` | 可供 standard gate 消费 |
| backtest 业务嗅探 | 5/5 HARD | 收益端过强, 不能标为 fully passed |

## 7. 残差归因

| 差异 | 归因标签 | 证据 | 优先级 |
|---|---|---|---|
| day 因子 IC 低于原文但 top 收益过强 | `[DATA_CONSUME] / [UNKNOWN]` | r2 修正后 IC 明显下降, top 年化仍约 60% | 高 |
| AVG 多空年化显著高于原文 | `[UNKNOWN] / [EXEC_CONSTRAINT]` | RankIC 低于原文, LS 年化仍 216.8% | 高 |
| 指数池维度不可精确对账 | `[EXEC_CONSTRAINT]` | 当前 only all_market, 缺历史指数成分 matrix | 中 |
| l2 维度缺失 | `[DATA]` | 当前仅 day/ms, 原文 avg 包含 l2 | 中 |
| 通用 sanity 仍报累计 IC 斜率过高 | `[ENGINE_AUDIT]` | `_summary.csv` soft breach 保留 | 中 |

## 8. 下一步路由

1. 允许进入 standard, 但必须使用 `--allow-suspect`, 并在 MANIFEST 中保留 `accepted_with_residual`、`suspect_breaches` 与本报告路径。
2. standard 后做增量推理时, 禁止静默用上一年模型替代缺失年份; `plan-model` 若出现 `model_year_aliases` 且未显式 allow, 必须停止。
3. 增量至 2025/2026 时, 若 checkpoint 缺失, 应走模型训练计划补齐年份 seed, 训练产物落 `.data/cache/factor/<style>/<factor>/artifacts/checkpoints/`。
4. 后续研究优先补历史指数成分池与交易成本/开盘成交约束, 再判断收益端偏强是否来自股票池与执行口径。

