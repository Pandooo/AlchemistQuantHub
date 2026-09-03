# CONSTRUCT_LOG — r15 (staleness 实盘对齐)

> Phase 2 (construct) | SPEC v0.8.0 | 2026-06-22
> 上游: SPEC §8 r15 声明 / standalone factor_momentum_r12 | 下游: `/auto-strategy-replicate:backtest`

## 目标

把 standalone 实盘脚本的 **PIT 活跃因子 (staleness)** 机制反向移植到 research `strategy.py`,
使回测的因子选择口径贴近实盘跟踪。单配置受控对比 (用户指定): 仅 `ICCALMAR / 沪深300 / W10 / K15`
一个口径 (= `R12_300_ICCALMAR_SW_K15_BM_W10`, 对齐 standalone `300_W10`), 做 staleness off vs on。

## 背景 (与 standalone 的差异)

| 机制 | research r9/r12 现状 | standalone | r15 处置 |
|---|---|---|---|
| 月末因子面板 | `源score.parquet.index ∩ month_ends`, **不 ffill** | 月末当天有 CSV 才进 | 一致, 不改 |
| 共识层 | `date not in fp.index → 跳过` | 同 | 一致, 不改 |
| **打分层资格** | **仅 "过去12月 IC 点数 ≥4", 无 staleness** | 22 交易日活跃因子门 | **r15 新增 staleness** |

后果: 停更 ≤8 月的因子 (仍凑 ≥4 IC 点) 在 research 继续占 top-15 名额 + 影响 cs z-score, 而实盘已剔除。

## 改动

### SPEC.md (v0.7.0 → v0.8.0)
- §3.2 新增参数 `stale_threshold_days` (None=R12 基线 / 22=r15)
- §4.2 Step1 补 r9/r12/r15 实际口径注记 (r3 "10交易日" 未实现, r15 参数化为 22)
- §8 新增 r15 单配置受控对比声明 (2 类)
- §10 新增 PIT 边界: staleness 安全 (无 look-ahead) + 残留 (score 回填值 vs 实盘到达值无解)

### exploration/strategy.py (6 处)
1. 模块级 `active_factors_at(date, factor_dates, calendar, threshold)` — PIT 活跃因子 (复刻 standalone)
2. `_load_r8_shared` 加载每因子日频 score 日期序列 → `data["factor_dates"]` (`columns=[]` 轻量读 index)
3. `_make_r8_cls` 加 `stale_threshold_days` 参数 + 闭包 `_stale_threshold_days`
4. `prepare()` 注入 `self._factor_dates` + `self._calendar` (=close.index 日频交易日历)
5. `_score_factors` 入口算 active, 循环 `if _active is not None and fkey not in _active: continue`
6. r15 工厂 `_mk_r15` + 2 类

### 策略类
| class | stale_threshold_days |
|---|---|
| `R15_300_ICCALMAR_SW_K15_BM_W10_STALE0` | `None` (R12 基线复现) |
| `R15_300_ICCALMAR_SW_K15_BM_W10_STALE22` | `22` (对齐 standalone) |

## Checkpoint 验证

| 检查 | 结果 |
|---|---|
| py_compile | PASS |
| import + r15 两类生成 (round=r15, bt 2020-01-01~2026-06-12) | PASS |
| `active_factors_at` PIT 逻辑 (合成数据, 含 look-ahead 反例 + 滞后边界) | PASS (单测 `tests/test_factor_momentum_r12_staleness.py` 复用同逻辑) |
| `factor_dates` 加载 (`columns=[]` 真实 r9 数据, 41 因子) | PASS |
| staleness 因子选择 (2026-05-29: STALE22 剔除 3 个掉队因子 deep_gru_only_day/gru_roe_20d/rnnfundbeta, 滞后 103-133 交易日) | PASS |
| **CP1/CP2 rqalpha event loop 跑通** (2024 全年: portfolio_rows=242, trades=713) | PASS |
| **STALE0 = R12 基线复现** (2024 区间 STALE0≡STALE22, 该区间无掉队因子) | PASS |
| **staleness 端到端生效** (2025-09~2026-06 掉队期: STALE0 ann=19.98% vs STALE22 ann=17.07%, 差 2.9pp) | PASS |

> **关键发现**: STALE22 (剔除掉队因子) 收益更低 (17.07% < 19.98%) — 停更因子在该段贡献正收益, 但实盘拿不到。
> STALE0 偏乐观, STALE22 才贴近实盘真实可达。这正是"贴近实际跟踪"的价值 (诚实降级)。

## 下一步

`/auto-strategy-replicate:backtest` — 全区间 (2020-01-01~2026-06-12) 跑 2 类, **同批对比** STALE22-STALE0
净影响 (规避跨批次上下文漂移); STALE0 应与 rounds/r12 同配置回归一致。
