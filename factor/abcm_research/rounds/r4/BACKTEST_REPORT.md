# R4 vs R3 Weekly 回测报告

## 口径

- 视图：`fair_r4_r3`
- 区间：2018-01-02 至 2026-06-29，共 2057 个交易日
- 交易：T0 信号、T+1 close 调仓；单边综合费率 0.0015
- universe/mask：R4 与 R3 完全同轴、同 finite mask
- 基准含义：仅 R3 Weekly 16/16；不创建等权或市场基准

## 绝对指标

| 频率 | 候选 | 年化收益 | Sharpe | 最大回撤 | IC | ICIR |
|---|---|---:|---:|---:|---:|---:|
| monthly | R4 8/8 | 14.9712% | 0.6769 | -34.7689% | 0.13228 | 4.0504 |
| monthly | R3 16/16 | 13.6545% | 0.6287 | -34.0183% | 0.13464 | 4.2553 |
| weekly | R4 8/8 | 22.1304% | 0.9015 | -34.3728% | 0.10884 | 6.5199 |
| weekly | R3 16/16 | 21.9617% | 0.8930 | -36.7066% | 0.10886 | 6.6830 |

## 相对结果

| 频率 | 期末 R4/R3 净值比 | 配对日收益年化均值差 | 描述性 95% CI（日收益差） |
|---|---:|---:|---:|
| monthly | 1.09854 | +1.1097% | [-0.00563%, +0.01444%] |
| weekly | 1.01134 | +0.1073% | [-0.00906%, +0.00991%] |

paired CI 使用 iid normal 的描述性假设，未调整自相关，因此只作描述，不作严格显著性推断；两个区间均包含 0。

## 产物位置

正式二进制结果保留在阿里云：

`/lakebase/panyue/aqh/factor/panyue/abcm_research/rounds/r4/results/weekly_r3_reuse_comparison/`

该目录门禁：37 个文件、2 个 `_SUCCESS.json`，包含 `comparison_manifest`、`summary`、`annual`、`nav_panel`、`relative_ratios`、`paired_daily_return_ci` 与 `coverage`。

---

# §7.1B 五路回测报告 (2026-07-24)

## 口径

- 视图：daily / intraday / weekly-recut / long = `fair_r4_r3`；short = `native_r4_only` (R4-only, --no-baseline)
- 区间：2018-01-02 至 **2026-06-01**，共 2038 个交易日，5535 只股票
- 交易：T0 信号、T+1 close 调仓；单边综合费率 0.0015 (P13)
- universe/mask：R4 与 R3 完全同轴、同 finite mask（5 路一致）
- 基线：daily/intraday/weekly-recut/long 复用 R3 同名 native 已完成回测（read-only reuse）；short 无基线
- gate：stage2_gate.json v3 PASS (checkpoint=150, serving=300, formal=3, resume=0)

## 执行汇总

| 实验 | 视图 | 新跑 | 复用 | 输入 | 相对对 | EXIT |
|---|---|---:|---:|---:|---:|---:|
| daily | fair_r4_r3 | 2 | 2 | 4 | 2 | 0 |
| intraday | fair_r4_r3 | 2 | 2 | 4 | 2 | 0 |
| weekly-recut | fair_r4_r3 | 2 | 2 | 4 | 2 | 0 |
| long tree | fair_r4_r3 | 2 | 2 | 4 | 2 | 0 |
| short tree | native_r4_only | 2 | 0 | 2 | 0 | 0 |
| **合计** | | **10** | **8** | **18** | **8** | — |

EXPECTED=(2 2 4 2) × 4 + (2 0 2 0) × 1，全部 PASS。

## 绝对指标

| 实验 | 频率 | 候选 | 年化收益 | Sharpe | 最大回撤 |
|---|---|---|---:|---:|---:|
| daily | monthly | R4 daily 8x8 | 12.01% | 0.581 | -37.17% |
| daily | weekly | R4 daily 8x8 | 15.26% | 0.694 | -38.33% |
| daily | monthly | R3 daily 16x16 | 9.59% | 0.494 | -36.40% |
| daily | weekly | R3 daily 16x16 | 16.15% | 0.729 | -39.40% |
| intraday | monthly | R4 intraday 8x8 | 12.46% | 0.603 | -37.10% |
| intraday | weekly | R4 intraday 8x8 | 17.38% | 0.786 | -39.21% |
| intraday | monthly | R3 intraday 16x16 | 12.63% | 0.610 | -35.53% |
| intraday | weekly | R3 intraday 16x16 | 16.65% | 0.760 | -38.28% |
| weekly-recut | monthly | R4 weekly 8x8 | 15.64% | 0.699 | -34.77% |
| weekly-recut | weekly | R4 weekly 8x8 | 23.33% | 0.939 | -34.37% |
| weekly-recut | monthly | R3 weekly 16x16 | 15.22% | 0.682 | -34.02% |
| weekly-recut | weekly | R3 weekly 16x16 | 23.78% | 0.950 | -36.71% |
| long tree | monthly | R4 long 8x8 | 18.11% | 0.760 | -36.02% |
| long tree | weekly | R4 long 8x8 | 27.74% | 1.055 | -36.16% |
| long tree | monthly | R3 long 16x16 | 15.53% | 0.682 | -37.20% |
| long tree | weekly | R3 long 16x16 | 28.46% | 1.087 | -36.32% |
| short tree | monthly | R4 short 8x8 | 14.64% | 0.681 | -37.36% |
| short tree | weekly | R4 short 8x8 | 24.41% | 1.006 | -36.44% |

## 相对结果（R4 vs R3，仅 fair_r4_r3 实验）

| 实验 | 频率 | 期末 R4/R3 净值比 | 年化均值差 | 描述性 95% CI |
|---|---|---:|---:|---:|
| daily | monthly | 1.193 | +2.20% | [+0.001%, +0.017%] |
| daily | weekly | 0.940 | -0.70% | [-0.011%, +0.005%] |
| intraday | monthly | 0.988 | -0.15% | [-0.011%, +0.010%] |
| intraday | weekly | 1.051 | +0.62% | [-0.008%, +0.013%] |
| weekly-recut | monthly | 1.030 | +0.32% | [-0.009%, +0.011%] |
| weekly-recut | weekly | 0.971 | -0.39% | [-0.011%, +0.008%] |
| long tree | monthly | 1.195 | +2.29% | [-0.001%, +0.020%] |
| long tree | weekly | 0.956 | -0.47% | [-0.011%, +0.007%] |

paired CI 使用 iid normal 描述性假设，未调整自相关，仅作描述不作严格推断；所有 CI 区间均包含 0 或下界极接近 0。

## 轴一致性验证

5 路 axis_identity 全部 PASS：
- common_shape = [2038, 5535]
- index_equal = True, columns_equal = True, finite_mask_equal = True
- finite_mask_sha256 = `a8dbd5eafb1298b5...` (5 路一致)

## 产物位置

| 实验 | 路径 |
|---|---|
| daily | `results/daily_r3_reuse_comparison/` |
| intraday | `results/intraday_r3_reuse_comparison/` |
| weekly-recut | `results/weekly_r3_reuse_comparison_2026h1/` |
| long tree | `results/stage2_tree_comparison/long/` |
| short tree | `results/stage2_tree_comparison/short/` |

> weekly-recut 注明区间 2026H1（--end 2026-06-01 重切同口径），不覆盖已交付的 `weekly_r3_reuse_comparison/`（原周度报告，区间至 2026-06-29）。

## 关键发现

1. **R4 8x8 vs R3 16x16**：monthly 模式下 R4 普遍更优（daily +0.087 Sharpe, long +0.078, weekly-recut +0.017），intraday 接近平手（-0.007）。
2. **weekly 优于 monthly**：全部 5 路实验中 weekly 的年化收益与 Sharpe 均显著高于 monthly（long tree 周度 Sharpe 突破 1.0）。
3. **配对 CI**：8 组相对对中，daily monthly 和 long tree monthly 的 CI 下界最接近正值（年化均值差 +2.2% / +2.3%），其余 CI 均明显跨 0。
4. **short tree**（R4-only native）周度 Sharpe 1.006、年化 24.41%，无 R3 同名基线可供对比。
5. **long tree** 是绝对收益最强的一路（monthly 18.11% / weekly 27.74%，周度 Sharpe 1.055）。
