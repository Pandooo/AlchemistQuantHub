# ALIGN REPORT — fundamental_factor_recon r4

> generated_at: 2026-06-01T16:56:06+08:00
> mode: full, single-factor-only
> status: DONE_WITH_WARNINGS_NEEDS_RERUN
> scope: 13 个 `RECON_*` 单因子; 不包含 MFE、复合因子、中证 500 指数增强 strategy

## §0 结论

r4 已完成 13 个单因子复现链路: construct CP0-2、score、标准 backtest、产物校验与单因子锚点对账均已跑完。

本轮不做 strategy, 因此 A7-A9、MFE、复合因子和指数增强只保留为研报背景, 不作为 r4 阻塞项。

单因子层结果可用于定位偏差, 但不能直接 standard:

- 终态 IC: 8/13 在原文 ±20% 内。
- 终态 ICIR: 8/13 在原文 ±20% 内。
- IC 胜率: 12/13 在原文 ±20% 内。
- leakage audit: 12 PASS, 1 WARN (`RECON_EPTTM_ZSCORE` 早期截面无有效 score), 0 FAIL。
- artifact validation: 0 FAIL, 13 WARN；WARN 来自 factor 内部 winsorize/zscore 与 backtest 层 winsorize/rank_pct 的重复处理域审计。2026-06-01 用户已裁决: 原文内已完成预处理, backtest 层不再重复处理, SPEC.7 已改为 `winsorize_sigma=None`, `standardize=none`。
- 仍需复核的核心偏差: `RECON_CON_EP` 显著低于原文; 当前最高置信根因为一致预期滚动净利润数据选择不等价: r4 使用 FY0/FY1 手工时间加权, 原文直接使用朝阳永续“分析师一致预期滚动净利润”。

**路由**: 暂不进入 standard。下一轮应先按新 SPEC.7 重跑 backtest; 同时补齐或构建朝阳永续 `con_np_roll` 历史 matrix 后重做 `RECON_CON_EP`。

## §1 运行产物

| 阶段 | 状态 | 证据 |
|---|---|---|
| SPEC 校验 | PASS | `validate_spec.py` |
| construct CP0-2 | PASS | `exploration/_checkpoints.json`: 26 PASS / 0 FAIL / 0 WARN |
| factor score | done | `rounds/r4/factors/*/score.parquet`: 13/13 |
| backtest | done | `rounds/r4/BACKTEST_REPORT.md`: 13/13 |
| artifact validation | WARN | 13 个 preprocess duplicate WARN, 无缺产物 FAIL |
| fitting scan | PASS | `check_fitting_behavior.py --round r4`: 0 findings |
| formula_diff | 工具限制 | 当前脚本只识别 SPEC §3 公式, 未识别 SPEC §4.2 公式表, 输出 13 个 `CODE_ONLY`; 不作为代码偏差证据 |

运行期数据 WARN:

- `gild_cn_eq_stock_industry_zx1_firstindustrycode`: raw mtime > matrix mtime, 建议后续走 matrix update。
- `gild_cn_eq_stock_dividinfo_ttm_totalcashdivicomrmb`: raw mtime > matrix mtime, 建议后续走 matrix update。

## §2 终态指标对账

| factor_code | IC | 原文IC | IC偏差 | ICIR | 原文ICIR | ICIR偏差 | IC胜率 | 原文胜率 | 胜率偏差 | leakage | preprocess |
|---|---:|---:|---:|---:|---:|---:|---:|---:|---:|---|---|
| RECON_QUART_EP | +0.0812 | 0.069 | +18% | +3.76 | 4.39 | -14% | 89.82% | 92.26% | -3% | PASS | WARN |
| RECON_QUART_NP_YOY | +0.0644 | 0.055 | +17% | +3.02 | 3.21 | -6% | 79.04% | 82.74% | -4% | PASS | WARN |
| RECON_EPTTM | +0.0532 | 0.055 | -3% | +2.52 | 2.81 | -10% | 76.05% | 79.76% | -5% | PASS | WARN |
| RECON_QUART_SP | +0.0559 | 0.041 | +36% | +2.12 | 1.45 | +46% | 70.66% | 63.69% | +11% | PASS | WARN |
| RECON_QUART_CFP | +0.0330 | 0.027 | +22% | +2.90 | 2.98 | -3% | 78.44% | 80.95% | -3% | PASS | WARN |
| RECON_BP | +0.0590 | 0.045 | +31% | +2.06 | 1.40 | +47% | 68.86% | 60.71% | +13% | PASS | WARN |
| RECON_CASH_VAL | +0.0411 | 0.036 | +14% | +2.11 | 1.77 | +19% | 68.86% | 64.88% | +6% | PASS | WARN |
| RECON_DIV_YIELD_TTM | +0.0345 | 0.042 | -18% | +1.80 | 2.71 | -34% | 66.47% | 79.76% | -17% | PASS | WARN |
| RECON_CON_EP | +0.0238 | 0.051 | -53% | +1.19 | 2.67 | -55% | 62.28% | 80.36% | -23% | PASS | WARN |
| RECON_QUART_ROE | +0.0501 | 0.046 | +9% | +2.10 | 2.16 | -3% | 73.05% | 75.00% | -3% | PASS | WARN |
| RECON_DELTA_ROE | +0.0571 | 0.049 | +17% | +3.65 | 3.61 | +1% | 86.23% | 85.71% | +1% | PASS | WARN |
| RECON_EPTTM_ZSCORE | +0.0889 | 0.070 | +27% | +4.49 | 3.63 | +24% | 92.77% | 88.10% | +5% | WARN | WARN |
| RECON_PB_ROE | +0.0895 | 0.076 | +18% | +3.87 | 3.70 | +5% | 84.43% | 86.90% | -3% | PASS | WARN |

## §3 中间锚点

| 锚点 | 原文 | r4 实测 | 判定 |
|---|---:|---:|---|
| A1: 回归重构 EPTTM IC 均值 | 0.058 | 0.0532 | within |
| A2: 回归重构 EPTTM ICIR | 2.18 | 2.5244 | within |
| A3: 回归重构 EPTTM IC 胜率 | 73.81% | 76.05% | within |
| A4: 传统 EPTTM IC 均值 | 0.035 | 未实现 | 背景对照, 不阻塞 |
| A5: 单季EP ↔ PB-ROE 截面相关 | 0.87 | 0.8125 | within |
| A6: 单季EP ↔ 单季ROE 截面相关 | 0.85 | 0.9069 | within |
| A7: 回归版复合因子 ICIR | 4.32 | 未实现 | out-of-scope |
| A8: 回归版复合因子 IC 胜率 | 91.07% | 未实现 | out-of-scope |
| A9: 回归版复合因子月均多头超额 | 1.10% | 未实现 | out-of-scope |

## §4 参数与实现审计

SPEC.7 与 r4 实际产物参数在生成时一致; 2026-06-01 用户裁决后 SPEC.7 已更新, r4 产物现为旧评价口径:

- score: `2010-01-01` ~ `2023-12-31`, `universe=all_market`, `adj_factor_field=None`。
- r4 backtest: `rebalance_period=20`, `entry_lag=1`, `n_groups=10`, `direction=high`, `winsorize_sigma=3.0`, `standardize=rank_pct`, `neutralize_industry=false`, `exclude_st=true`, `exclude_suspended=true`, `exclude_untradeable=false`。
- 新 SPEC.7: `winsorize_sigma=None`, `standardize=none`; 需新轮次重跑后才能消除 13 个 duplicate WARN。
- 代码版本已对齐 SPEC v0.2.0。
- 本轮修复了 `_slog()` 对 object dtype 财务截面的数值化问题; 该修复不改变公式, 仅避免 `np.sign` 在混合 float/object Series 上报错。

preprocess WARN 裁决:

- factor 定义层的 `winsorize_mad_1 / zscore_1 / neutralize_size / neutralize_industry / winsorize_mad_2 / zscore_2` 对应原文图10的因子构造流程。
- r4 backtest 层 `winsorize_sigma=3.0` / `standardize=rank_pct` 与 factor 定义层同类处理重复。
- 2026-06-01 用户裁决: 既然原文内已做, backtest 不重复做; SPEC.7 已改为 `winsorize_sigma=None` / `standardize=none`。r4 结果保留为旧口径审计证据, 不作为 standard 证据。

## §5 per-anchor 偏差审计

| 锚点 | 偏差 | 初步归因 | 建议 | 优先级 |
|---|---|---|---|---|
| RECON_CON_EP | IC -53%, ICIR -55%, 胜率 -23% | `[DATA_CONSUME]` + `[FACTOR_SPEC]` r4 没有消费朝阳永续原生 `con_np_roll`, 而是使用 FY0/FY1 手工时间加权; 该替代未被原文支持 | 补齐 / 构建 `con_np_roll` 历史 matrix, 修 SPEC.5/4.5 与 factor.py 后重跑 | 高 |
| RECON_QUART_SP | IC +36%, ICIR +46% | `[DATA_CONSUME]` 或 `[EXEC_CONSTRAINT]` 待查; 方向为显著强于原文 | 抽样核对营业收入 matrix 与原文 Wind 口径; 检查 backtest winsorize/rank_pct 是否放大稳定性 | 中 |
| RECON_BP | IC +31%, ICIR +47% | `[DATA_CONSUME]` 或 `[EXEC_CONSTRAINT]` 待查 | 核对净资产字段与市值字段口径; 复核 backtest 评价层处理 | 中 |
| RECON_EPTTM_ZSCORE | IC +27%, ICIR +24%, leakage WARN | `[CALC_LOGIC]` 或 `[EXEC_CONSTRAINT]`; 早期滚动窗口有空截面 WARN | 复核 244 日窗口与 Step4/Step5 输入裁决; 必要时补消融 | 中 |
| RECON_DIV_YIELD_TTM | ICIR -34% | `[DATA_CONSUME]` 分红 TTM matrix 有 stale WARN, 且 Wind/GILD 分红口径可能不同 | 先更新/复核分红 matrix, 再评估是否数据差异 | 中 |
| preprocess duplicate WARN | 13/13 WARN | `[EXEC_CONSTRAINT]` factor 定义层与 backtest 层重复 winsorize/standardize | 用户已裁决改 SPEC.7, 新轮次重跑 | 高 |

### §5.1 RECON_CON_EP 穿透审计

原文 p35 的定义是“分析师一致预期滚动净利润除以市值”, 公式写为 `ln(Con_np_roll)=β·ln(MV)+α+ε`, 数据来源标注 Wind + 朝阳永续。原文没有写 FY0/FY1 手工加权公式, 而是直接命名 `Con_np_roll`。

r4 实现与数据选择:

- `factor.py` 使用 `gogoal_cn_eq_stock_consensus_1d_con_np_fy0` 与 `gogoal_cn_eq_stock_consensus_1d_con_np_fy1`, 公式为 `(12-m)/12*FY0 + m/12*FY1`。
- 这两个 matrix 的元数据写明: `ann_date=con_date`, 但 `biz_date=YYYY-12-31`。FactorRunner 加载双 index matrix 时会 drop `ann_date` 后按 `biz_date` 去重, 再对稀疏年度行 CQ 前填到交易日历; 因此日频一致预期在多数月份会退化为上一年末状态, 不等价于原文 p35 的日频 `Con_np_roll`。
- 这两个 matrix 仅保留 `con_np` 数值, 未保留 `con_np_type` / `con_np_hisdate`。GoGoal raw 文档中 `con_np_type=3` 为数据模拟, 只能作为指数估值测算, 不能作为个股预测值; `con_np_type=4` 为沿用数据。
- raw 抽样显示 `con_np_type=3/4` 在历史数据中占比不低, r4 当前 matrix 无法过滤或审计这些样本。

可用数据事实:

- `.data/raw/gogoal/consensus_roll/2026.parquet` 已有原生 `con_np_roll` 字段, 但当前只覆盖 2026 年, 不能直接用于 2010-2023 回测; 已补 raw README / FIELD_INDEX / registry, 等待远端导出历史分区。
- `.data/raw/mkt/cn_eq_stock_forecast/2026.parquet` 也有 `con_np_roll` 字段, 说明内部 MKT / GoGoal 均存在 TTM 滚动一致预期净利润口径, 但历史全量尚未落地。
- `.data/matrix/` 目前没有 `con_np_roll` 历史 matrix。

审计结论: `RECON_CON_EP` 低于原文不应优先解释为随机差异。当前最高置信差异是 r4 用 FY0/FY1 手工重建了 `Con_np_roll`, 且 FY0/FY1 matrix 的 `biz_date=预测年度年末` 使日频一致预期在执行层被年度化/前填; 同时该口径丢失预测类型过滤信息。原文更可能使用朝阳永续原生 TTM 滚动一致预期净利润。修复方向是补齐 `consensus_roll.con_np_roll` 2010-2023 raw, 按 matrix-build 落 `gogoal_cn_eq_stock_consensus_roll_1d_con_np_roll` 后替换 `RECON_CON_EP` 的输入。

## §6 下一步

1. 不做 strategy, r4 单因子复现产物保留为旧口径审计证据。
2. `standard` 继续 blocked。
3. 新开一轮: 用 SPEC.7 `winsorize_sigma=None` / `standardize=none` 重跑 13 个单因子 backtest。
4. 对 `RECON_CON_EP`: 先补齐 / 构建原生 `con_np_roll` 历史 matrix, 再修 factor.py 与 SPEC.5/4.5 并重跑。
