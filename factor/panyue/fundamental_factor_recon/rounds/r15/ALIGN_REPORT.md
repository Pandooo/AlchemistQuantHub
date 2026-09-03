# ALIGN_REPORT — fundamental_factor_recon r15

> 生成日期: 2026-06-03
> 模式: scoped
> Round: r15
> SPEC 版本: r15 raw-state matrix migration
> 原始来源: 基本面因子的重构 —— 因子选股系列之一〇二 (东方证券, 杨怡玲, 2024-03-21)

本报告只覆盖用户在 2026-06-03 指出的下架 matrix 影响范围: `RECON_CON_EP` 与 `RECON_DIV_YIELD_TTM`。r15 继承 r14 的正式评价域, 只替换不合规 matrix 依赖, 不改变截面回归公式、后处理顺序或 backtest 参数。

---

## §0 概览

| 项 | 结果 |
|---|---:|
| 因子数 | 2 |
| artifact validation | PASS |
| backtest_suspect | false |
| preprocess_duplicate_check | 2/2 PASS |
| leakage_audit | 2/2 PASS |

**本轮判定**: `accepted_with_residual`。两个因子的 raw-state matrix 迁移已完成, 工程产物和前视审计通过; 与原文锚点仍存在数据口径残差, 不通过调参贴合。

---

## §3 结果差距审查

### §3.1 锚点对齐

| factor_code | 原文IC | r15 IC | IC偏差 | 原文ICIR | r15 ICIR | ICIR偏差 | 原文胜率 | r15胜率 | 胜率偏差 | 判定 |
|---|---:|---:|---:|---:|---:|---:|---:|---:|---:|---|
| `RECON_CON_EP` | 0.051 | 0.0476 | -6.6% | 2.67 | 2.6652 | -0.2% | 80.36% | 73.65% | -6.7pp | accepted_residual |
| `RECON_DIV_YIELD_TTM` | 0.042 | 0.0273 | -35.1% | 2.71 | 1.6739 | -38.2% | 79.76% | 65.87% | -13.9pp | accepted_residual |

### §3.2 数据合约复审

| factor_code | r14 依赖 | r15 依赖 | 审计结论 |
|---|---|---|---|
| `RECON_CON_EP` | `gogoal_cn_eq_stock_consensus_roll_1d_con_np_roll` | `gogoal_cn_eq_stock_consensus_roll_raw_1d_con_np_roll` | 使用 GoGoal `consensus_roll.con_np_roll` raw-state matrix; 不在 matrix 层 smoothing/blending |
| `RECON_DIV_YIELD_TTM` | `ricequant_cn_eq_stock_financial_1d_dividend_amount_ttm0` | GILD 分红事件 raw-state 四矩阵 | TTM 聚合迁入 factor consumer: 已实施分红、除权日在 T 前 365 日内、T 日可见 |

### §3.3 偏差归因判定

| 锚点组 | 归因标签 | 证据 |
|---|---|---|
| `RECON_CON_EP` | `[DATA]` / `[EXEC_CONSTRAINT]` | raw-state roll matrix 与 r14 指标一致量级, ICIR=2.6652 贴近原文 2.67; IC 与胜率残差延续 r14 |
| `RECON_DIV_YIELD_TTM` | `[DATA]` | 旧预聚合 TTM 分红 matrix 被撤下后, r15 使用 GILD 事件流按可见日与除权日聚合; 与 RiceQuant `dividend_amount_ttm0` 及原文供应商口径不同 |
| leakage | 无 `[EXEC_LEAKAGE]` | 两个因子均由 runner PIT 切片; 分红事件额外按 `exdividate <= T` 过滤 |

---

## §4 SPEC 审计

`factor.py` 与 SPEC.4/4.5/4.5.1 一致:

- `RECON_CON_EP`: `Con_np_roll = gogoal_cn_eq_stock_consensus_roll_raw_1d_con_np_roll`。
- `RECON_DIV_YIELD_TTM`: `TTM_div` 在 `calc()` 内由 `totalcashdivicomrmb / ifdividend / eventprocedure / exdividate_days` 聚合。
- backtest 参数沿用 SPEC.7: `2010-01-01` 至 `2023-12-31`, `rebalance_period=20`, `entry_lag=1`, `winsorize_sigma=None`, `standardize=none`, `adj_factor_field=ricequant_cn_eq_stock_quote_1d_adj_factor`。

---

## §5 引擎合规

| 检查 | 结果 |
|---|---|
| FactorRunner score | PASS |
| run_score_backtest 标准产物 | PASS |
| validate_artifacts | PASS |
| leakage_audit | PASS |
| standard_low_frequency | PASS |
| preprocess duplicate | PASS |

通用 warning: score 后处理阶段提示 `ricequant_cn_eq_stock_industry_change_industry_code` raw mtime 晚于 matrix mtime, 需要单独走 matrix update 修复水位。该 warning 不来自本轮两个因子的下架 matrix 修复, 不影响本轮因子值主输入。

---

## §7 综合结论

r15 可进入标准化, 但状态应继续保留 `accepted_with_residual`。标准化范围仅为:

- `RECON_CON_EP`
- `RECON_DIV_YIELD_TTM`

入库后必须保留 raw-state matrix 依赖, 不再引用已下架的 legacy derived / pre-aggregated matrix。
